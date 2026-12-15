# Recent Changes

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
