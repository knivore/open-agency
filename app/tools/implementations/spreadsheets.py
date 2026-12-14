from __future__ import annotations

import ast
import json
import os
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from stat import S_IMODE
from tempfile import NamedTemporaryFile
from typing import Any

from PIL import Image as PILImage, ImageOps
from filelock import FileLock, Timeout
from openpyxl import load_workbook
from openpyxl.cell import MergedCell
from openpyxl.drawing.image import Image as OpenPyxlImage
from openpyxl.styles import Alignment, Font
from openpyxl.worksheet.worksheet import Worksheet
from pydantic import BaseModel, Field

IMAGE_WIDTH = 700
IMAGE_HEIGHT = 467
WIDTH_FUDGE_FACTOR = 0.142857
HEIGHT_FUDGE_FACTOR = 0.75


class ExcelImageInput(BaseModel):
    sheet_name: str = Field(..., description="The excel sheet name where the image will be embedded in")
    excel_file_path: str = Field(..., description="The Excel file path")
    image_path: str = Field(..., description="The image path of the image that will be embedded in the excel file")
    serial_number: int = Field(..., description="The serial number of testcase that will offset the rows in the excel")
    header_title: str | None = Field(default=None, description="The header text you want to add to the Excel file")


class ExcelJSONInput(BaseModel):
    sheet_name: str = Field(..., description="The excel sheet name where the json text will be embedded in")
    excel_file_path: str = Field(..., description="The Excel file path")
    json_file_path: str = Field(..., description="The JSON data file path")
    serial_number: int = Field(..., description="The serial number of testcase that will offset the rows in the excel")


class ExcelTextInput(BaseModel):
    sheet_name: str = Field(..., description="The excel sheet name where the text will be embedded in")
    excel_file_path: str = Field(..., description="The Excel file path")
    text_file_path: str = Field(..., description="The text data file path")
    serial_number: int = Field(..., description="The serial number of testcase that will offset the rows in the excel")
    header_title: str | None = Field(default=None, description="The header text you want to add to the Excel file")


def _column_name(index: int) -> str:
    name = ""
    while index >= 0:
        name = chr(index % 26 + ord("A")) + name
        index = index // 26 - 1
    return name


def _column_index(column: str) -> int:
    index = 0
    for char in column.upper():
        index = index * 26 + (ord(char) - ord("A") + 1)
    return index - 1


def _ensure_header_column(ws: Worksheet, title: str, offset: int, current_prefix: str | None = None) -> str:
    for col_idx, col in enumerate(ws.iter_cols(min_row=offset, max_row=offset, min_col=1, max_col=ws.max_column),
                                  start=1):
        cell = col[0]
        if isinstance(cell, MergedCell):
            cell = ws.cell(row=cell.row, column=cell.column)
        if cell.value == title:
            return _column_name(col_idx - 1)

    if current_prefix is not None:
        cell_prefix = current_prefix
    else:
        first_cell = ws.cell(row=offset, column=1).value
        next_index = 0 if ws.max_column <= 1 and first_cell in (None, "") else ws.max_column
        cell_prefix = _column_name(next_index)
    header_cell = f"{cell_prefix}{offset}"
    ws[header_cell] = title
    ws[header_cell].font = Font(bold=True)
    return cell_prefix


def _row_offset_for(row_offset: dict[str, Any] | None, sheet_name: str) -> int:
    return int((row_offset or {}).get(sheet_name, 0)) + 1


def _save_workbook(workbook, path: Path) -> None:
    # Stage beside the original so a failed save cannot leave it truncated.
    mode = S_IMODE(path.stat().st_mode)
    with NamedTemporaryFile(dir=path.parent, suffix=path.suffix, delete=False) as handle:
        staged = Path(handle.name)
    try:
        workbook.save(staged)
        staged.chmod(mode)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def _write_workbook(
        excel_file_path: str, sheet_name: str, apply: Callable[[Worksheet], str | None], *, output: str,
) -> str | dict[str, str]:
    try:
        path = Path(excel_file_path).resolve()
        with FileLock(f"{path}.lock", timeout=60):
            # Keep the existing workbook's write-access requirement before replacing it.
            with path.open("r+b"):
                pass
            workbook = load_workbook(path)
            try:
                error = apply(workbook[sheet_name])
                if error is not None:
                    return {"Error Message": error}
                _save_workbook(workbook, path)
            finally:
                workbook.close()
    except FileNotFoundError:
        return {"Error Message": f"Excel file not found: {excel_file_path}"}
    except KeyError:
        return {"Error Message": f"Sheet name '{sheet_name}' not found in the workbook"}
    except Timeout:
        return {"Error Message": "File lock timeout exceeded. Could not access the Excel file."}
    except Exception as exc:
        return {"Error Message": f"Failed to save workbook: {exc}"}
    return str({"Success Message": f"{output} uploaded to Excel and successfully saved."})


def _set_text_cell(worksheet: Worksheet, column: str, row: int, value: Any) -> None:
    cell = worksheet[f"{column}{row}"]
    cell.value = value
    cell.alignment = Alignment(wrap_text=True)
    worksheet.column_dimensions[column].width = 50


def write_excel_text(
        text_file_path: str,
        sheet_name: str,
        excel_file_path: str,
        serial_number: int,
        *,
        header_title: str | None = None,
        row_offset: dict[str, Any] | None = None,
        **_: Any,
) -> Any:
    title = header_title or "Text Output"
    offset = _row_offset_for(row_offset, sheet_name)

    def apply(worksheet: Worksheet) -> None:
        text_data = Path(text_file_path).read_text(encoding="utf-8")
        column = _ensure_header_column(worksheet, title, offset)
        _set_text_cell(worksheet, column, serial_number + offset, text_data)

    return _write_workbook(excel_file_path, sheet_name, apply, output="Text")


def _read_json_file(file_path: str) -> dict[str, Any] | None:
    if not os.path.exists(file_path):
        return None
    try:
        with open(file_path, "r", encoding="utf-8") as handle:
            return json.load(handle)
    except json.JSONDecodeError:
        try:
            with open(file_path, "r", encoding="utf-8") as handle:
                parsed = ast.literal_eval(handle.read())
                return parsed if isinstance(parsed, dict) else {"content": parsed}
        except (ValueError, SyntaxError, FileNotFoundError):
            return None


def write_excel_json(
        json_file_path: str,
        sheet_name: str,
        excel_file_path: str,
        serial_number: int,
        *,
        row_offset: dict[str, Any] | None = None,
        **_: Any,
) -> Any:
    offset = _row_offset_for(row_offset, sheet_name)
    text_data = _read_json_file(json_file_path)
    if text_data is None:
        return {"Error Message": f"Invalid or missing JSON file: {json_file_path}"}

    def apply(worksheet: Worksheet) -> None:
        next_column = None
        for key, value in text_data.items():
            column = _ensure_header_column(worksheet, key, offset, next_column)
            _set_text_cell(worksheet, column, serial_number + offset, value)
            next_column = _column_name(_column_index(column) + 1)

    return _write_workbook(excel_file_path, sheet_name, apply, output="JSON")


def _resize_image(image_file: Path) -> BytesIO:
    data = BytesIO()
    with PILImage.open(image_file) as source:
        image = ImageOps.contain(source, (IMAGE_WIDTH, IMAGE_HEIGHT), PILImage.Resampling.LANCZOS)
        image.save(data, format=source.format, quality=95, optimize=True)
    data.seek(0)
    return data


def _insert_image(worksheet: Worksheet, cell_prefix: str, cell_row: int, image_path: str) -> str | None:
    image_file = Path(image_path)
    if not image_file.exists():
        return f"The image file at {image_path} does not exist."

    image_data = _resize_image(image_file)
    worksheet.column_dimensions[cell_prefix].width = IMAGE_WIDTH * WIDTH_FUDGE_FACTOR
    if not worksheet.row_dimensions[cell_row].height or worksheet.row_dimensions[
        cell_row].height < IMAGE_HEIGHT * HEIGHT_FUDGE_FACTOR:
        worksheet.row_dimensions[cell_row].height = IMAGE_HEIGHT * HEIGHT_FUDGE_FACTOR
    image_to_store = OpenPyxlImage(image_data)
    image_to_store.anchor = f"{cell_prefix}{cell_row}"
    worksheet.add_image(image_to_store)
    return None


def write_excel_image(
        sheet_name: str,
        excel_file_path: str,
        image_path: str,
        serial_number: int,
        *,
        header_title: str | None = None,
        save_all_ss_ind: bool = False,
        row_offset: dict[str, Any] | None = None,
        **_: Any,
) -> Any:
    title = header_title or "Image Results"
    offset = _row_offset_for(row_offset, sheet_name)

    def apply(worksheet: Worksheet) -> str | None:
        first_column = _ensure_header_column(worksheet, title, offset)
        if not os.path.isdir(image_path):
            return _insert_image(worksheet, first_column, serial_number + offset, image_path)
        images = sorted(name for name in os.listdir(image_path) if name.endswith((".png", ".jpg", ".jpeg")))
        if not save_all_ss_ind:
            if not images:
                return f"No image files found in directory: {image_path}"
            images = images[-1:]
        column_index = _column_index(first_column)
        for index, name in enumerate(images, start=column_index):
            error = _insert_image(worksheet, _column_name(index), serial_number + offset, os.path.join(image_path, name))
            if error:
                return error
        return None

    return _write_workbook(excel_file_path, sheet_name, apply, output="Images")


SPREADSHEET_WRITERS = {
    "agency.excel.write-text": ("text_file_path", write_excel_text),
    "agency.excel.write-json": ("json_file_path", write_excel_json),
    "agency.excel.write-image": ("image_path", write_excel_image),
}


__all__ = [
    "ExcelImageInput",
    "ExcelJSONInput",
    "ExcelTextInput",
    "write_excel_image",
    "write_excel_json",
    "write_excel_text",
]
