# Feature Specs

Genre: standard
Status: active

Most of these are **retroactive** specifications: they document how Tinbox *already* behaves,
feature by feature, extracted from the shipped code. They exist so that future changes have a
written contract to check against, and so a reviewer can tell intended behaviour from an
accident.

Specs carrying a `ROLO-NNNN` id in their filename are the other kind: written **before** the
code, as the contract an implementer builds to, and gated by a cold read before coding began.
Every spec here carries the `Genre:` / `Status:` / `Describes:` header; what the id-carrying
ones additionally record is the gate that ran and what it found.

Tinbox is a small app, so this set is small.

| Spec | Covers |
|------|--------|
| [vault-format-and-crypto.md](vault-format-and-crypto.md) | On-disk file format, key derivation, encryption, file permissions, migration |
| [entries-and-fields.md](entries-and-fields.md) | Entry data model, fields, sensitive masking, field colour classification, add/edit/delete |
| [categories.md](categories.md) | Category model, grouped sidebar, drag-and-drop, management dialog |
| [search.md](search.md) | Sidebar search behaviour and match rules |
| [import-export-backup.md](import-export-backup.md) | Text import + preview, encrypted backup/restore, plaintext export |
| [master-password.md](master-password.md) | Create, unlock, and change the master password |
| [totp-codes.md](totp-codes.md) | 2FA seed detection, RFC 6238 codes, the live Code row |
| [auto-lock.md](auto-lock.md) | Auto-lock on idle, sleep and screen lock, manual Lock, and what locking tears down |
| [clipboard-auto-clear.md](clipboard-auto-clear.md) | Copying a secret and wiping it again |
| [ROLO-0037-auto-update.md](ROLO-0037-auto-update.md) | Opt-in signed auto-update: the check, the Ed25519 gate, the install and relaunch |
| [ROLO-0042-windows-auto-update.md](ROLO-0042-windows-auto-update.md) | The same update on Windows: the PowerShell helper, test builds, and the live test on a Windows PC |
| [ROLO-0012-csv-import-export.md](ROLO-0012-csv-import-export.md) | CSV import from five password managers or by column mapping, and a lossless CSV export |

## Spec format

Each spec states its **Behaviour** as numbered invariants (INV-n) — testable statements of
what must be true — followed by **Notes** on rationale or edge cases. An invariant is the unit
a test or a reviewer checks. When behaviour changes, update the affected INV in the same commit
and reflect it in `CHANGELOG.md`.

New specs for planned work (see `ROADMAP.md`) are written *before* implementation and are run
through the `review-contract` cold-read gate before coding begins.
