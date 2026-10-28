# First pull request for folder search keyboard controls

**Reserved for the maintainer's friend.** Do not implement this task as part of the
agent's release work. It is a small usability improvement, not a release blocker.

The folder sidebar already has search and an X button that clears the filter.
Improve the keyboard behavior: Escape clears the folder filter, and activating
the X button returns focus to the search input. No backend, schema, permission,
dependency or storage changes are needed.

## Where to start

- [Development setup](DEVELOPMENT.md) and [contribution guide](../../CONTRIBUTING.md).
- [Sidebar.tsx](../web/src/ui/Sidebar.tsx): find `aria-label="Search folders"` and
  `aria-label="Clear folder search"`. The `query` state controls this filter.
- [sidebar-menu-regression.mjs](../benchmarks/organization/sidebar-menu-regression.mjs)
  and [folder-picker-regression.mjs](../benchmarks/organization/folder-picker-regression.mjs)
  show the existing real-browser interaction-test conventions.

Use a ref to the existing input and a shared clear handler if useful. Keep the
change confined to folder search; the library search, Project search, dialogs,
folder selection and expanded-folder state are separate workflows.

## Acceptance criteria

1. With text in the folder-search input, Escape clears the filter and keeps focus
   in that input. The normal unfiltered tree returns.
2. Escape on an empty folder-search input does not change navigation or open/close
   another control. Escape elsewhere keeps its existing behavior.
3. The X button works with mouse, Enter and Space; clearing returns focus to the
   folder-search input. Keep its accessible name, `Clear folder search`.
4. Clearing does not change the selected folder, selected models, active Project,
   expanded folders or stored content. It sends no content-mutating API requests.
5. Filtering to zero matches and then clearing still works. The X button is absent
   for an empty query, and typing continues normally after clearing.
6. Add an automated browser regression for the Escape and button/focus behavior.
   A static HTML assertion alone cannot prove keyboard interaction or focus.

## Suggested first PR workflow

Ask the maintainer which branch to target, then branch from that revision:

```sh
git switch -c feat/folder-search-keyboard-reset
```

Start with the small Sidebar change, add the regression, and run the focused web
check from the repository root:

```sh
make verify-web
```

The maintainer can help run the existing production-HTTPS `folder-picker` browser
workflow against the PR images in Chromium, Firefox and WebKit. See the
[browser harness instructions](../benchmarks/browser-runtime/README.md).
The full gate is `make verify`; do not add a new test framework or package just
for this task.

Suggested PR title: **Improve folder search keyboard reset and focus**.
Explain the before/after behavior, list the checks actually run, and link the
browser result. A screenshot is optional; keyboard behavior needs the regression.

Exclude unrelated formatting, Make Plate changes, release configuration, `.env`,
test artifacts, personal paths and generated files. The maintainer reviews and
merges the PR; this reservation does not create a GitHub issue or publish a branch.
