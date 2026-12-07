"""Local destination selection. Nothing here reads or modifies the camera."""
import re
from pathlib import Path

from .naming import RESERVED

def sku_folder(parent: Path, sku: str, *, create: bool = False) -> Path:
    parent = Path(parent)
    sku = sku.strip()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}', sku) or sku.upper() in RESERVED:
        raise ValueError('Use 1–80 letters, numbers, hyphens or underscores for the SKU.')
    if not parent.is_absolute() or not parent.is_dir():
        raise ValueError('Choose an existing, accessible SKU parent folder.')
    root = parent.resolve(strict=True)
    target = root / sku
    if target.is_symlink() or getattr(target, 'is_junction', lambda: False)():
        raise ValueError('The SKU folder cannot be a shortcut, link or junction.')
    if create:
        target.mkdir(exist_ok=True)
    if not target.is_dir() or target.resolve(strict=True).parent != root:
        raise ValueError('Choose or create an ordinary folder under the SKU parent.')
    return target
