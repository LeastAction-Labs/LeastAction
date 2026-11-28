from src.core.am.storage.gdrive import GoogleDriveStore
from src.core.am.storage.onedrive import OneDriveStore
from src.core.am.storage.schema import FileStore


DRIVE_TYPE = "connection.drive"  # Google Drive knowledge connector, doubling as storage
ONEDRIVE_TYPE = "connection.onedrivestorage"
# item_type -> (google_auth/microsoft_auth field name, store class, folder-id field name).
# The Drive knowledge connector uses "storage_folder_id" (distinct from its own
# "item_ids" KB-picker field); OneDriveStorage has no other field to collide with.
STORAGE_TYPES: dict[str, tuple[str, type[FileStore], str]] = {
    DRIVE_TYPE: ("google_auth", GoogleDriveStore, "storage_folder_id"),
    ONEDRIVE_TYPE: ("microsoft_auth", OneDriveStore, "folder_id"),
}
AUTH_FIELD = {t: f[0] for t, f in STORAGE_TYPES.items()}
PROVIDER_TYPES = {"gdrive": (DRIVE_TYPE,), "onedrive": (ONEDRIVE_TYPE,)}
BODY_MAX = 500_000  # doc_wiki.body max_length — the base64 payload must fit
INLINE_BYTES_MAX = (BODY_MAX // 4) * 3  # raw bytes that survive base64 within it
