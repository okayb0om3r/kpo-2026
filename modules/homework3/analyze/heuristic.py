from io import BytesIO
from pathlib import PurePosixPath
from zipfile import BadZipFile, ZipFile


SOURCE_SUFFIXES = {".java", ".kt", ".py", ".js", ".ts", ".go", ".rs", ".cs", ".cpp", ".c"}
MAX_ZIP_ENTRIES = 1000


def check_artifact(filename, content):
    if not content:
        return False, "Файл пуст."

    suffix = PurePosixPath(filename).suffix.lower()
    if suffix in SOURCE_SUFFIXES:
        try:
            source = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            return False, "Исходник должен быть текстовым файлом в UTF-8."
        if not source.strip() or "\x00" in source:
            return False, "В файле нет непустого текстового исходника."
        return True, f"Найден непустой текстовый исходник {suffix} в UTF-8."
    if suffix != ".zip":
        return False, "Ожидается ZIP-архив или исходник с поддерживаемым расширением."

    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
    except (BadZipFile, UnicodeError, ValueError):
        return False, "Не удалось прочитать структуру ZIP-архива."

    if len(entries) > MAX_ZIP_ENTRIES:
        return False, f"В ZIP-архиве больше {MAX_ZIP_ENTRIES} записей."
    sources = []
    for entry in entries:
        path = PurePosixPath(entry.filename)
        ignored = any(part.startswith(".") or part == "__MACOSX" for part in path.parts)
        encrypted = bool(entry.flag_bits & 1)
        if (not entry.is_dir() and entry.file_size > 0 and not ignored and not encrypted
                and path.suffix.lower() in SOURCE_SUFFIXES):
            sources.append(entry)
    if not sources:
        return False, "В ZIP-архиве нет непустых незашифрованных исходников."
    return True, f"По каталогу ZIP найдено непустых незашифрованных исходников: {len(sources)}."
