# OAuth Token Vault

The token vault encrypts access and refresh tokens with Fernet authenticated encryption using the configured OAuth encryption key. Ciphertext is stored per owner/provider/provider-user identity. Reads require the same tenant tuple, revoked credentials are never returned, and a refresh replaces the existing credential row. Missing/invalid keys or unauthenticated ciphertext fail closed.

The key must be a valid Fernet URL-safe base64 key. Production key provisioning, rotation, backup, and revocation at Yahoo remain operational requirements. This module does not claim a live Yahoo OAuth round trip.
