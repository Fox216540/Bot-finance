from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qsl

import pandas as pd
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from db import add_record, delete_record, get_categories, get_records, get_stats, update_record


BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
INIT_DATA_MAX_AGE = int(os.getenv("INIT_DATA_MAX_AGE", "86400"))
WEB_DIRECTORY = Path(__file__).parent / "web"

app = FastAPI(title="Bot Finance Web App", docs_url=None, redoc_url=None)


def get_telegram_user_id(request: Request) -> int:
	if not BOT_TOKEN:
		raise HTTPException(status_code=503, detail="Bot authentication is not configured")

	init_data = request.headers.get("X-Telegram-Init-Data", "")
	if not init_data or len(init_data) > 10_000:
		raise HTTPException(status_code=401, detail="Open this app from Telegram")

	try:
		pairs = parse_qsl(init_data, keep_blank_values=True, strict_parsing=True)
	except ValueError:
		raise HTTPException(status_code=401, detail="Invalid Telegram authorization") from None

	data = dict(pairs)
	if len(data) != len(pairs):
		raise HTTPException(status_code=401, detail="Invalid Telegram authorization")

	received_hash = data.pop("hash", "")
	if not received_hash:
		raise HTTPException(status_code=401, detail="Invalid Telegram authorization")

	check_string = "\n".join(f"{key}={value}" for key, value in sorted(data.items()))
	secret_key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
	expected_hash = hmac.new(
		secret_key,
		check_string.encode(),
		hashlib.sha256,
	).hexdigest()
	if not hmac.compare_digest(expected_hash, received_hash):
		raise HTTPException(status_code=401, detail="Invalid Telegram authorization")

	try:
		auth_date = int(data["auth_date"])
		telegram_user = json.loads(data["user"])
		user_id = int(telegram_user["id"])
	except (KeyError, TypeError, ValueError, json.JSONDecodeError):
		raise HTTPException(status_code=401, detail="Invalid Telegram authorization") from None

	now = int(time.time())
	if auth_date > now + 30 or now - auth_date > INIT_DATA_MAX_AGE or user_id < 1:
		raise HTTPException(status_code=401, detail="Telegram authorization has expired")

	return user_id


class RecordCreate(BaseModel):
	model_config = ConfigDict(extra="forbid")

	type: Literal["profit", "consum"]
	amount: float = Field(gt=0, le=1_000_000_000, allow_inf_nan=False)
	currency: str = Field(min_length=1, max_length=12)
	category: str | None = Field(default=None, max_length=80)
	description: str | None = Field(default=None, max_length=500)
	date: date | None = None

	@field_validator("currency")
	@classmethod
	def normalize_currency(cls, value: str) -> str:
		normalized = value.strip().upper()
		if not normalized:
			raise ValueError("Currency is required")
		return normalized

	@field_validator("category", "description")
	@classmethod
	def normalize_optional_text(cls, value: str | None) -> str | None:
		cleaned = value.strip() if value else ""
		return cleaned or None


class RecordUpdate(BaseModel):
	model_config = ConfigDict(extra="forbid")

	amount: float | None = Field(default=None, gt=0, le=1_000_000_000, allow_inf_nan=False)
	currency: str | None = Field(default=None, min_length=1, max_length=12)
	category: str | None = Field(default=None, max_length=80)
	description: str | None = Field(default=None, max_length=500)
	date: date | None = None

	@field_validator("currency")
	@classmethod
	def normalize_currency(cls, value: str | None) -> str | None:
		if value is None:
			return value
		normalized = value.strip().upper()
		if not normalized:
			raise ValueError("Currency is required")
		return normalized

	@field_validator("category", "description")
	@classmethod
	def normalize_optional_text(cls, value: str | None) -> str | None:
		cleaned = value.strip() if value else ""
		return cleaned or None


def record_to_dict(record) -> dict:
	return {
		"id": record.id,
		"type": record.type,
		"amount": record.amount,
		"currency": record.currency,
		"category": record.category,
		"description": record.description,
		"date": record.date.isoformat(),
	}


def require_valid_period(year: int | None, month: int | None) -> None:
	if month is not None and year is None:
		raise HTTPException(status_code=422, detail="Year is required when month is set")


@app.get("/healthz")
def healthcheck() -> dict[str, str]:
	return {"status": "ok"}


@app.get("/api/profile")
def profile(user_id: int = Depends(get_telegram_user_id)) -> dict[str, int]:
	return {"user_id": user_id}


@app.get("/api/categories")
def categories(user_id: int = Depends(get_telegram_user_id)) -> list[str]:
	return get_categories(user_id)


@app.get("/api/records")
def records(
	year: int | None = Query(default=None, ge=1900, le=2200),
	month: int | None = Query(default=None, ge=1, le=12),
	user_id: int = Depends(get_telegram_user_id),
) -> list[dict]:
	require_valid_period(year, month)
	return [record_to_dict(record) for record in get_records(user_id, year, month)]


@app.get("/api/stats")
def stats(
	year: int | None = Query(default=None, ge=1900, le=2200),
	month: int | None = Query(default=None, ge=1, le=12),
	user_id: int = Depends(get_telegram_user_id),
) -> dict:
	require_valid_period(year, month)
	income_rows, expense_rows, category_rows = get_stats(user_id, year, month)
	return {
		"income": [{"currency": currency, "amount": amount} for currency, amount in income_rows],
		"expense": [{"currency": currency, "amount": amount} for currency, amount in expense_rows],
		"by_category": [
			{
				"category": category,
				"type": record_type,
				"currency": currency,
				"amount": amount,
			}
			for category, record_type, currency, amount in category_rows
		],
	}


@app.post("/api/records", status_code=201)
def create_record(
	payload: RecordCreate,
	user_id: int = Depends(get_telegram_user_id),
) -> dict[str, int]:
	record_id = add_record(
		user_id,
		payload.type,
		payload.amount,
		payload.currency,
		payload.category,
		payload.description,
		payload.date,
	)
	return {"id": record_id}


@app.patch("/api/records/{record_id}")
def edit_record(
	record_id: int,
	payload: RecordUpdate,
	user_id: int = Depends(get_telegram_user_id),
) -> dict[str, bool]:
	updates = payload.model_dump(exclude_unset=True)
	if not updates:
		raise HTTPException(status_code=400, detail="No changes were provided")

	for field, value in updates.items():
		if field in {"amount", "currency", "date"} and value is None:
			raise HTTPException(status_code=422, detail=f"{field} cannot be empty")
		if field == "date":
			value = value.strftime("%d/%m/%Y")
		elif value is None:
			value = ""

		if not update_record(user_id, record_id, field, str(value)):
			raise HTTPException(status_code=404, detail="Record not found")

	return {"updated": True}


@app.delete("/api/records/{record_id}")
def remove_record(
	record_id: int,
	user_id: int = Depends(get_telegram_user_id),
) -> dict[str, bool]:
	if not delete_record(user_id, record_id):
		raise HTTPException(status_code=404, detail="Record not found")
	return {"deleted": True}


@app.get("/api/export.xlsx")
def export_xlsx(user_id: int = Depends(get_telegram_user_id)) -> Response:
	records = get_records(user_id)
	if not records:
		raise HTTPException(status_code=404, detail="No records to export")

	rows = [
		{
			"Дата": record.date.isoformat(),
			"Тип": "Доход" if record.type == "profit" else "Расход",
			"Сумма": record.amount,
			"Валюта": record.currency,
			"Категория": record.category or "",
			"Описание": record.description or "",
		}
		for record in records
	]
	output = BytesIO()
	with pd.ExcelWriter(output, engine="openpyxl") as writer:
		pd.DataFrame(rows).to_excel(writer, sheet_name="Операции", index=False)

	return Response(
		content=output.getvalue(),
		media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
		headers={"Content-Disposition": 'attachment; filename="finance.xlsx"'},
	)


@app.get("/")
def index() -> FileResponse:
	return FileResponse(WEB_DIRECTORY / "index.html")


app.mount("/static", StaticFiles(directory=WEB_DIRECTORY), name="static")
