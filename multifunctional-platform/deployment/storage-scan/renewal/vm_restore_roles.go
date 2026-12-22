package renewal

import (
	"bytes"
	"errors"
)

// Match bytes.splitlines(): CR, LF and CRLF, without an extra final line.
func nextRoleLine(raw *[]byte) []byte {
	b := *raw
	i := bytes.IndexAny(b, "\r\n")
	if i < 0 {
		*raw = nil
		return b
	}
	*raw = b[i+1:]
	if b[i] == '\r' && len(*raw) > 0 && (*raw)[0] == '\n' {
		*raw = (*raw)[1:]
	}
	return b[:i]
}

func restoreRoleBootstrap(raw []byte, admin string) ([]byte, error) {
	mismatch := errors.New("STORAGE_RESTORE_ROLE_BOOTSTRAP_MISMATCH")
	if !enginePGName.MatchString(admin) {
		return nil, mismatch
	}
	create := []byte("CREATE ROLE " + admin + ";")
	bootstrap := make([]byte, 0, len(raw))
	seen := false
	for len(raw) > 0 {
		line := nextRoleLine(&raw)
		if bytes.Equal(line, create) {
			if seen {
				return nil, mismatch
			}
			seen = true
			continue
		}
		bootstrap = append(bootstrap, line...)
		bootstrap = append(bootstrap, '\n')
	}
	if !seen {
		return nil, mismatch
	}
	if len(bootstrap) == 0 {
		return []byte("\n"), nil
	}
	return bootstrap, nil
}

// Only the session-specific pg_dumpall restrict keys may change.
func roleContentLine(raw *[]byte) ([]byte, bool) {
	for len(*raw) > 0 {
		line := nextRoleLine(raw)
		if !bytes.HasPrefix(line, []byte("\\restrict ")) && !bytes.HasPrefix(line, []byte("\\unrestrict ")) {
			return line, true
		}
	}
	return nil, false
}

func sameRestoredRoles(expected, actual []byte) bool {
	for {
		a, ok := roleContentLine(&expected)
		b, other := roleContentLine(&actual)
		if ok != other || !bytes.Equal(a, b) {
			return false
		}
		if !ok {
			return true
		}
	}
}
