# OAuth State Security

OAuth state values are generated from cryptographically secure randomness. Only a SHA-256 digest is persisted. Each state is bound to an authenticated tenant and provider, expires within a bounded lifetime, and is consumed by a conditional database update to prevent replay. The raw state is returned only to the initiating server-side authorization flow.

This is the state primitive only; callback URL validation, PKCE support, token exchange, encryption-at-rest, and end-to-end OAuth integration remain separate requirements.
