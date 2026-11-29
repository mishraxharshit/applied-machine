// ingest: a tiny HTTP collector. Your agent POSTs each trace here; we append
// it to a JSONL file that tracetune (Python) can read later.
// Why Go: cheap concurrency, one static binary, ideal for network services.
//
// Security defaults (production traces often contain personal data):
//   - listens on 127.0.0.1 only unless ADDR says otherwise
//   - refuses to start on a non-loopback address without INGEST_TOKEN
//   - bearer-token auth with constant-time comparison
//   - request size, header size and connection timeouts
//   - trace file is created owner-only (0600) and capped (MAX_FILE_BYTES)
//   - trace contents are never written to the log
package main

import (
	"crypto/sha256"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"sync"
	"time"
)

// 1 MiB per trace.
const maxBodyBytes = 1 << 20

// 1 GiB default file cap; set MAX_FILE_BYTES=0 for unlimited.
const defaultMaxFile = 1 << 30

const minTokenLength = 16
const bearerPrefix = "Bearer "

var errStorageFull = errors.New("storage limit reached")

type config struct {
	path     string
	token    string // empty = no auth (only allowed on loopback, or with INGEST_ALLOW_NO_AUTH=true)
	maxBytes int64  // 0 = unlimited
}

type server struct {
	cfg config
	mu  sync.Mutex
}

func env(k, def string) string {
	if v := os.Getenv(k); v != "" {
		return v
	}
	return def
}

func isLoopback(addr string) bool {
	host, _, err := net.SplitHostPort(addr)
	if err != nil {
		return false
	}
	if host == "localhost" {
		return true
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}

func tokenEqual(a, b string) bool {
	ha, hb := sha256.Sum256([]byte(a)), sha256.Sum256([]byte(b))
	return subtle.ConstantTimeCompare(ha[:], hb[:]) == 1
}

func (s *server) authorized(r *http.Request) bool {
	if s.cfg.token == "" {
		return true
	}
	h := r.Header.Get("Authorization")
	if !strings.HasPrefix(h, bearerPrefix) {
		return false
	}
	return tokenEqual(h[len(bearerPrefix):], s.cfg.token)
}

// validate returns an empty string if the trace is acceptable, otherwise a
// short message. It never echoes values back, only field names.
func validate(t map[string]any) string {
	for _, k := range []string{"trace_id", "input", "output"} {
		if _, ok := t[k]; !ok {
			return "missing field: " + k
		}
	}
	switch id := t["trace_id"].(type) {
	case string:
		if id == "" {
			return "trace_id must not be empty"
		}
	case float64:
	default:
		return "trace_id must be a string or number"
	}
	for _, k := range []string{"input", "output"} {
		if _, ok := t[k].(string); !ok {
			return k + " must be a string"
		}
	}
	if v, ok := t["steps"]; ok && v != nil {
		if _, isList := v.([]any); !isList {
			return "steps must be a list"
		}
	}
	if v, ok := t["feedback"]; ok && v != nil {
		f, isNum := v.(float64)
		if !isNum || (f != 1 && f != -1) {
			return "feedback must be 1, -1 or null"
		}
	}
	return ""
}

func (s *server) appendLine(line []byte) error {
	s.mu.Lock()
	defer s.mu.Unlock()

	if s.cfg.maxBytes > 0 {
		var size int64
		if st, err := os.Stat(s.cfg.path); err == nil {
			size = st.Size()
		} else if !errors.Is(err, os.ErrNotExist) {
			return err
		}
		if size+int64(len(line))+1 > s.cfg.maxBytes {
			return errStorageFull
		}
	}

	f, err := os.OpenFile(s.cfg.path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return err
	}
	if _, err := f.Write(append(line, '\n')); err != nil {
		_ = f.Close()
		return err
	}
	return f.Close()
}

func (s *server) handleTraces(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		w.Header().Set("Allow", http.MethodPost)
		http.Error(w, "POST only", http.StatusMethodNotAllowed)
		return
	}
	if !s.authorized(r) {
		w.Header().Set("WWW-Authenticate", "Bearer")
		http.Error(w, "unauthorized", http.StatusUnauthorized)
		return
	}

	body, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxBodyBytes))
	if err != nil {
		var tooBig *http.MaxBytesError
		if errors.As(err, &tooBig) {
			http.Error(w, "body too large", http.StatusRequestEntityTooLarge)
			return
		}
		http.Error(w, "could not read body", http.StatusBadRequest)
		return
	}

	var t map[string]any
	if json.Unmarshal(body, &t) != nil || t == nil {
		http.Error(w, "invalid JSON", http.StatusBadRequest)
		return
	}
	if msg := validate(t); msg != "" {
		http.Error(w, msg, http.StatusBadRequest)
		return
	}

	// json.Marshal output never contains a raw newline, so one trace = one line.
	line, err := json.Marshal(t)
	if err != nil {
		http.Error(w, "invalid JSON", http.StatusBadRequest)
		return
	}

	if err := s.appendLine(line); err != nil {
		if errors.Is(err, errStorageFull) {
			http.Error(w, "storage limit reached", http.StatusInsufficientStorage)
			return
		}
		log.Printf("storage error: %v", err) // error only; never log trace contents
		http.Error(w, "storage error", http.StatusInternalServerError)
		return
	}
	w.WriteHeader(http.StatusAccepted)
}

func (s *server) routes() http.Handler {
	mux := http.NewServeMux()
	mux.HandleFunc("/healthz", func(w http.ResponseWriter, _ *http.Request) {
		_, _ = w.Write([]byte("ok"))
	})
	mux.HandleFunc("/v1/traces", s.handleTraces)
	return mux
}

func main() {
	addr := env("ADDR", "127.0.0.1:8080")
	cfg := config{
		path:     env("TRACES_FILE", "data/traces.jsonl"),
		token:    os.Getenv("INGEST_TOKEN"),
		maxBytes: defaultMaxFile,
	}
	if v := os.Getenv("MAX_FILE_BYTES"); v != "" {
		n, err := strconv.ParseInt(v, 10, 64)
		if err != nil || n < 0 {
			log.Fatal("MAX_FILE_BYTES must be a non-negative integer (0 = unlimited)")
		}
		cfg.maxBytes = n
	}
	if cfg.token != "" && len(cfg.token) < minTokenLength {
		log.Fatalf("INGEST_TOKEN must be at least %d characters", minTokenLength)
	}
	if cfg.token == "" && !isLoopback(addr) && os.Getenv("INGEST_ALLOW_NO_AUTH") != "true" {
		log.Fatalf("refusing to listen on %s without authentication: set INGEST_TOKEN "+
			"(recommended) or INGEST_ALLOW_NO_AUTH=true if something else protects this port", addr)
	}
	if err := os.MkdirAll(filepath.Dir(cfg.path), 0o700); err != nil {
		log.Fatal(err)
	}

	s := &server{cfg: cfg}
	srv := &http.Server{
		Addr:              addr,
		Handler:           s.routes(),
		ReadHeaderTimeout: 5 * time.Second,
		ReadTimeout:       15 * time.Second,
		WriteTimeout:      15 * time.Second,
		IdleTimeout:       60 * time.Second,
		MaxHeaderBytes:    1 << 16,
	}
	authMode := "token required"
	if cfg.token == "" {
		authMode = "NO AUTH"
	}
	log.Printf("ingest listening on %s (%s), writing to %s", addr, authMode, cfg.path)
	log.Fatal(srv.ListenAndServe())
}
