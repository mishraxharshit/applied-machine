package main

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func newTestServer(t *testing.T, token string, maxBytes int64) (*server, string) {
	t.Helper()
	path := filepath.Join(t.TempDir(), "traces.jsonl")
	return &server{cfg: config{path: path, token: token, maxBytes: maxBytes}}, path
}

func post(s *server, body string, headers map[string]string) *httptest.ResponseRecorder {
	req := httptest.NewRequest(http.MethodPost, "/v1/traces", strings.NewReader(body))
	for k, v := range headers {
		req.Header.Set(k, v)
	}
	rec := httptest.NewRecorder()
	s.routes().ServeHTTP(rec, req)
	return rec
}

const goodTrace = `{"trace_id":"a","input":"hi","output":"hello"}`

func TestAcceptsValidTraceAndWritesOneLine(t *testing.T) {
	s, path := newTestServer(t, "", 0)
	if rec := post(s, goodTrace, nil); rec.Code != http.StatusAccepted {
		t.Fatalf("want 202, got %d", rec.Code)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Count(string(data), "\n") != 1 {
		t.Fatalf("want exactly one line, got %q", data)
	}
}

func TestNewlinesInValuesDoNotSplitLines(t *testing.T) {
	s, path := newTestServer(t, "", 0)
	post(s, `{"trace_id":"a","input":"line1\nline2","output":"x"}`, nil)
	data, _ := os.ReadFile(path)
	if strings.Count(string(data), "\n") != 1 {
		t.Fatalf("embedded newline leaked into JSONL: %q", data)
	}
}

func TestRejectsBadInput(t *testing.T) {
	cases := map[string]string{
		"not json":         `hello`,
		"json null":        `null`,
		"missing output":   `{"trace_id":"a","input":"hi"}`,
		"input not string": `{"trace_id":"a","input":5,"output":"x"}`,
		"empty trace_id":   `{"trace_id":"","input":"i","output":"x"}`,
		"trace_id object":  `{"trace_id":{},"input":"i","output":"x"}`,
		"steps not list":   `{"trace_id":"a","input":"i","output":"x","steps":"no"}`,
		"bad feedback":     `{"trace_id":"a","input":"i","output":"x","feedback":2}`,
		"bool feedback":    `{"trace_id":"a","input":"i","output":"x","feedback":true}`,
	}
	for name, body := range cases {
		s, path := newTestServer(t, "", 0)
		if rec := post(s, body, nil); rec.Code != http.StatusBadRequest {
			t.Errorf("%s: want 400, got %d", name, rec.Code)
		}
		if _, err := os.Stat(path); err == nil {
			t.Errorf("%s: file must not be created for rejected input", name)
		}
	}
}

func TestMethodNotAllowed(t *testing.T) {
	s, _ := newTestServer(t, "", 0)
	req := httptest.NewRequest(http.MethodGet, "/v1/traces", nil)
	rec := httptest.NewRecorder()
	s.routes().ServeHTTP(rec, req)
	if rec.Code != http.StatusMethodNotAllowed {
		t.Fatalf("want 405, got %d", rec.Code)
	}
}

func TestBodyTooLarge(t *testing.T) {
	s, _ := newTestServer(t, "", 0)
	big := `{"trace_id":"a","input":"` + strings.Repeat("x", maxBodyBytes) + `","output":"y"}`
	if rec := post(s, big, nil); rec.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("want 413, got %d", rec.Code)
	}
}

func TestAuth(t *testing.T) {
	token := "0123456789abcdef-secret"
	s, _ := newTestServer(t, token, 0)

	if rec := post(s, goodTrace, nil); rec.Code != http.StatusUnauthorized {
		t.Errorf("no header: want 401, got %d", rec.Code)
	}
	if rec := post(s, goodTrace, map[string]string{"Authorization": "Bearer wrong-token-value"}); rec.Code != http.StatusUnauthorized {
		t.Errorf("wrong token: want 401, got %d", rec.Code)
	}
	if rec := post(s, goodTrace, map[string]string{"Authorization": token}); rec.Code != http.StatusUnauthorized {
		t.Errorf("missing Bearer prefix: want 401, got %d", rec.Code)
	}
	if rec := post(s, goodTrace, map[string]string{"Authorization": "Bearer " + token}); rec.Code != http.StatusAccepted {
		t.Errorf("good token: want 202, got %d", rec.Code)
	}
}

func TestHealthzNeedsNoAuth(t *testing.T) {
	s, _ := newTestServer(t, "0123456789abcdef-secret", 0)
	req := httptest.NewRequest(http.MethodGet, "/healthz", nil)
	rec := httptest.NewRecorder()
	s.routes().ServeHTTP(rec, req)
	if rec.Code != http.StatusOK {
		t.Fatalf("want 200, got %d", rec.Code)
	}
}

func TestStorageLimit(t *testing.T) {
	s, _ := newTestServer(t, "", 100)
	if rec := post(s, goodTrace, nil); rec.Code != http.StatusAccepted {
		t.Fatalf("first write: want 202, got %d", rec.Code)
	}
	for i := 0; i < 5; i++ {
		post(s, goodTrace, nil)
	}
	if rec := post(s, goodTrace, nil); rec.Code != http.StatusInsufficientStorage {
		t.Fatalf("over limit: want 507, got %d", rec.Code)
	}
}

func TestFileIsOwnerOnly(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("unix permissions only")
	}
	s, path := newTestServer(t, "", 0)
	post(s, goodTrace, nil)
	st, err := os.Stat(path)
	if err != nil {
		t.Fatal(err)
	}
	if perm := st.Mode().Perm(); perm != 0o600 {
		t.Fatalf("want 0600, got %o", perm)
	}
}

func TestIsLoopback(t *testing.T) {
	yes := []string{"127.0.0.1:8080", "localhost:8080", "[::1]:8080"}
	no := []string{":8080", "0.0.0.0:8080", "10.0.0.5:8080", "[::]:8080", "garbage"}
	for _, a := range yes {
		if !isLoopback(a) {
			t.Errorf("%q should be loopback", a)
		}
	}
	for _, a := range no {
		if isLoopback(a) {
			t.Errorf("%q should NOT be loopback", a)
		}
	}
}
