# Recent Changes

## 2026-12 (Layout, Search/Filter, Pin & Tags, Autostart, Bulk Download & Folder Persistence)

### Search, file-type filter & layout alignment
- Reduced horizontal outer padding on `header`, `main`, and `.panel` for better content width and aligned controls/rows consistently across desktop and mobile.
- Added search bar (matches filename, sender, or `#tag`) and file-type dropdown (**Photos, Videos, Documents, Text, Audio, Archives, Other**) across **Private**, **Public**, and **Received**.
- Added `Escape` close support for the file preview modal.

### File pinning & searchable tags
- Added `POST /api/file/meta` (`lanx_core/server.py`, `lanx_core/state.py`, `lanx_core/utils.py`) supporting `pinned` and up to 8 `tags` per file (synced via mesh gossip for owned files; local overrides stored in `local_meta` for received files).
- Pinned files sort to the top of each tab.
- Added **Pin** and **Tag** row buttons, clickable `#tag` chips on file rows, live-searchable `#tag` suggestions under the search toolbar (including matches across tabs), and a streamlined **Manage tags** modal with live search over existing tags and a single **Save** action.

### Login autostart
- Added `lanx_core/autostart.py`, `--autostart {on,off}` CLI flag, `GET /api/autostart/status`, `POST /api/autostart`, and the **Start with machine** toggle in **Settings** (Linux XDG `.desktop`, macOS `LaunchAgents`, Windows `Startup`).

### Download UX, bulk save & persistent folder
- Redesigned the download dialog (`#dlmodal`) with plain-English **Save to folder on this computer** and **Download in browser** cards, plus 1-click single-file downloads for phones/remote browsers.
- Added `POST /api/download/bulk` (`bulk_download_to_dir()` and shared `build_zip_archive()` in `lanx_core/transfer.py`) supporting **Save N files to folder** and **Save as ZIP to folder**.
- Serialized `AppState.save()` (`_save_lock`), target file moves (`_dl_file_lock`), and unique `.tmp` filenames in `save_raw()` to prevent concurrent bulk download races.
- Fixed `download_file()` so saved downloads no longer duplicate back into **Private**.
- Persisted chosen download folders across single/bulk downloads, folder browser selections, and restarts (preserving saved `downloads_dir` when `--downloads` is passed).

### Verification
- `python3 -m py_compile lanx.py lanx_core/*.py scripts/*.py tests/*.py`
- `node --check lanx_core/ui/app.js && node --check lanx_core/ui/portal.js`
- `python3 -m unittest discover -s tests -v` (20 tests passed)

## 2026-03 (Web UI + file actions)

### UI layout
- Moved the **Upload files** section to the right column.
- Kept the left column focused on **Uploaded files** (Private / Public / Received tabs).

### File selection and bulk actions
- Added file checkboxes for **Private**, **Public**, and **Received** lists.
- Added **Select all / Unselect all** (with selected count) for the active tab.
- Added bulk actions:
  - **Make public**
  - **Make private**
  - **Download**
  - **Delete** (for owned files) / **Remove** (for received files)

### Bulk download options
- Bulk download modal now supports:
  - **Download individually (default)** for browser downloads
  - **Download as ZIP folder**
  - **Save individually to path** (host save-to-folder flow)
- Added backend endpoint: `GET /api/files/archive?ids=<id1,id2,...>&name=<name>.zip`
  - Builds a ZIP from selected visible files (local or remote peer files) and streams it as a download.

### Preview and file-type UI improvements
- Added photo/video thumbnails in file rows.
- Added file preview modal (click icon/name) for:
  - Images
  - Videos
  - Audio
  - Text files/text notes
- Improved video/audio/text icons and styling.
- Added filename hover tooltip/title so long names are readable.

### Text note behavior
- Pasted/attached text is saved as a **text item** (label-based name in UI, not shown as a generated `.txt` filename).
- **Copy** on text items copies the actual text content (not a link).
- Downloading/exporting text notes uses a `.txt` filename (including ZIP export normalization for extension-less text notes).

### Verification
- `python3 -m py_compile lanx_core/server.py`
- `node --check lanx_core/ui/app.js`
- `python3 -m unittest discover -s tests -v` (17 tests passed)
