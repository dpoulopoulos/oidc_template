## 📝 Summary

<!-- What does this PR do, and why? Keep it short. -->

## 🔗 Related issue

<!-- Use a closing keyword so the issue closes on merge, e.g. "Closes #12". -->

Closes #

## 🏷️ Type of change

- [ ] 🐛 Bug fix
- [ ] ✨ New feature
- [ ] 🔑 New OAuth provider
- [ ] ♻️ Refactor (no change in behavior)
- [ ] 📚 Documentation
- [ ] 🧪 Tests
- [ ] 🤖 CI / tooling
- [ ] 📦 Dependency update
- [ ] 💥 Breaking change (API, settings or database schema)

## 🛠️ What changed

<!-- List the main changes, layer by layer where it helps. -->

- **Routes:**
- **Services:**
- **Repositories:**
- **Models:**

## 🧪 How to test

<!-- Steps a reviewer can follow to see the change work. -->

1.
2.

## 🔐 Security checklist

<!-- Fill in when the PR touches login, tokens, cookies or user data. Otherwise, delete this section. -->

- [ ] 🙈 No secrets, tokens or `.env` values are committed or logged.
- [ ] 🎫 Tokens are checked for signature, issuer, audience, expiry and type.
- [ ] 🍪 Cookies are `HttpOnly`, `SameSite=Lax`, and `Secure` outside `local`.
- [ ] ↪️ Redirects only go to `FRONTEND_HOST`. There is no open redirect.

## ✅ Checklist

- [ ] 🧹 `make format` and `make lint` pass.
- [ ] 🧪 `make test-unit` passes, and new code has tests.
- [ ] 🗄️ A migration is included if a model changed (`alembic check` is clean).
- [ ] ⚙️ `.env.example` is updated if a setting was added or removed.
- [ ] 📚 The README is updated if setup or behavior changed.

## 📸 Screenshots / logs

<!-- Optional. Paste request/response examples or logs. Remove all secrets first. -->
