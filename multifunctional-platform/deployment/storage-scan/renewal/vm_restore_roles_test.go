package renewal

import (
	"strings"
	"testing"
)

func TestRestoreRoleBootstrap(t *testing.T) {
	for _, tc := range []struct{ raw, want string }{
		{"CREATE ROLE admin;", "\n"},
		{"CREATE ROLE admin;\n\n", "\n"},
		{"\\restrict x\r\nCREATE ROLE admin;\r\n\rALTER ROLE admin LOGIN;\n\\unrestrict x", "\\restrict x\n\nALTER ROLE admin LOGIN;\n\\unrestrict x\n"},
		{"CREATE ROLE admin;\rCREATE ROLE admin2;\n-- CREATE ROLE admin;\n", "CREATE ROLE admin2;\n-- CREATE ROLE admin;\n"},
	} {
		input := []byte(tc.raw)
		out, e := restoreRoleBootstrap(input, "admin")
		if e != nil || string(out) != tc.want || string(input) != tc.raw {
			t.Fatal("bootstrap mismatch", e)
		}
	}
	for _, raw := range []string{"", "CREATE ROLE admin; ", " CREATE ROLE admin;", "CREATE ROLE admin2;", "CREATE ROLE admin;\rCREATE ROLE admin;\n"} {
		if out, e := restoreRoleBootstrap([]byte(raw), "admin"); out != nil || e == nil || e.Error() != "STORAGE_RESTORE_ROLE_BOOTSTRAP_MISMATCH" {
			t.Fatal("admin count")
		}
	}
	for _, name := range []string{"", "A", "a;", "x\ny", strings.Repeat("x", 64)} {
		if _, e := restoreRoleBootstrap([]byte("CREATE ROLE "+name+";"), name); e == nil {
			t.Fatal("admin scope")
		}
	}
}

func TestSameRestoredRoles(t *testing.T) {
	const raw = "\\restrict A\r\nCREATE ROLE admin;\rALTER ROLE admin LOGIN;\n\\unrestrict A\n"
	const sql = "CREATE ROLE admin;\nALTER ROLE admin LOGIN;"
	for _, actual := range []string{sql, "\\restrict B\n" + sql + "\n\\unrestrict B", sql + "\r\n"} {
		if !sameRestoredRoles([]byte(raw), []byte(actual)) {
			t.Fatal("equivalent role dump")
		}
	}
	for _, extra := range []string{"", "\\restrict", "\\unrestrict", "\\restrict\tA", " \\restrict A", "-- comment", "\v", "\xff"} {
		if sameRestoredRoles([]byte(raw), []byte(sql+"\n"+extra+"\n")) {
			t.Fatal("extra line ignored")
		}
	}
	if sameRestoredRoles([]byte(raw), []byte(strings.Replace(sql, "LOGIN", "NOLOGIN", 1))) || sameRestoredRoles(nil, []byte("\n")) {
		t.Fatal("change missed")
	}
}
