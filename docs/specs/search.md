# Spec: Search

Genre: spec
Status: active
Describes: current

Retroactive spec for sidebar search (`search_entries`, `MainWindow._on_search_changed`,
`MainWindow._refresh_list`).

## Behaviour

- **INV-1** Search is case-insensitive. The query is split into words at whitespace (ROLO-0009).
- **INV-2** An entry matches when **every** word is a substring of at least one of: its `name`,
  its `category`, any of its `tags`, any field `label`, any field `value`, or its `notes`. The words may match in
  different places and in any order, so a one-word query is plain substring matching.
- **INV-3** Field *values* are searched — including sensitive ones — so a user can find an entry
  by a known password even though the value is masked in the detail view. With "ask for the
  master password again" on (`master-password.md` INV-12) sensitive values are left out: the
  number of matches would tell a guesser what they hold. Test:
  `test_ROLO0123_search_does_not_look_at_hidden_values`.
- **INV-4** Results are returned sorted by entry name, case-insensitive.
- **INV-5** While a query, a category filter or a tag filter is active the sidebar shows a flat list of
  matches with **no category grouping**, regardless of whether categories exist.
- **INV-5a** When the vault has categories, a drop-down above the list offers "All categories",
  each category, and "Uncategorised" (which includes an entry naming a category the vault no
  longer lists). It narrows the list, and any active query, to that category. It is hidden when
  there are no categories, and falls back to "All categories" if the chosen one is deleted.
- **INV-5b** While any entry carries a tag, a second drop-down offers "All tags" and each tag
  (`all_tags`), and narrows the list the same way, together with the category filter and the
  query (ROLO-0119). It falls back to "All tags" when the chosen tag is gone. Test:
  `test_ROLO0119_a_tag_filter_narrows_the_list_and_goes_with_its_last_tag`.
- **INV-6** The count label reads "`N` of `M` entries" while a search or a filter is active
  (matches out of total); with no active query it reads "`M` entries". The noun is singularised — "entry" for
  exactly one, else "entries" (via `ngettext`), agreeing with `M`.
- **INV-7** Clearing the search restores the normal view (grouped if categories exist, else
  flat) and re-selects the current entry if it is still visible. The query is stripped first, so
  a whitespace-only query counts as no active search (normal view).

## Notes

- Matching stops at the first matching field per entry (no duplicate rows).
- `search_entries(vault, query, category=None)` is a pure function, covered in
  `tests/test_vault.py` and `tests/test_regressions.py`.
