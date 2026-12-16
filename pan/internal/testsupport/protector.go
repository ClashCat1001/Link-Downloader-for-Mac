// Package testsupport 提供 Go 测试夹具。
package testsupport

// Protector 让测试在临时目录读写凭证数据，无需访问用户的钥匙串。
type Protector struct{}

func (Protector) Protect(data []byte) ([]byte, error)   { return data, nil }
func (Protector) Unprotect(data []byte) ([]byte, error) { return data, nil }
