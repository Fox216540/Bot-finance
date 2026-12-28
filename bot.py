import asyncio
import os
import pandas as pd
from aiogram import Bot, Dispatcher
from aiogram.types import (
	InlineKeyboardButton,
	InlineKeyboardMarkup,
	MenuButtonWebApp,
	Message,
	FSInputFile,
	WebAppInfo,
)
from aiogram import F
import uvicorn

from pathlib import Path

from datetime import datetime, date

from db import (
	init_db,
	add_record,
	get_categories,
	get_by_category,
	get_records,
	get_stats,
	update_record,
	delete_record
)
from webapp import app as web_app

TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not TOKEN:
	raise RuntimeError("Set BOT_TOKEN in the environment before starting the bot")

WEBAPP_URL = os.getenv("WEBAPP_URL", "").strip()

bot = Bot(token=TOKEN)
dp = Dispatcher()



# ---------- HELPERS ----------

HELP_TEXTS = {
	"profit": (
		"Формат:\n"
		"/profit:сумма:валюта[:категория][:дд/мм/гггг][:описание]\n\n"
		"Примеры:\n"
		"/profit:100:EUR\n"
		"/profit:100:EUR:salary\n"
		"/profit:100:EUR:salary:10/02/2026\n"
		"/profit:100:EUR:salary:10/02/2026:January"
	),
	"consum": (
		"Формат:\n"
		"/consum:сумма:валюта[:категория][:дд/мм/гггг][:описание]\n\n"
		"Примеры:\n"
		"/consum:15.5:EUR\n"
		"/consum:15.5:EUR:food\n"
		"/consum:15.5:EUR:food:01/02/2026:pizza"
	),
	"stat": (
		"Формат:\n"
		"/stat\n"
		"/stat:month:MM/YYYY\n"
		"/stat:year:YYYY\n\n"
		"Примеры:\n"
		"/stat\n"
		"/stat:month:02/2026\n"
		"/stat:year:2027"
	),
	"edit": (
		"Формат:\n"
		"/edit:id:поле:значение\n\n"

		"Доступные поля:\n"
		"amount — сумма\n"
		"currency — валюта\n"
		"category — категория\n"
		"date — дата (ДД/ММ/ГГГГ)\n"
		"description — описание\n\n"

		"Примеры:\n"
		"/edit:12:amount:120\n"
		"/edit:12:currency:USD\n"
		"/edit:12:category:freelance\n"
		"/edit:12:date:15/02/2026\n"
		"/edit:12:description:Updated note"
	),
	"delete": (
		"Формат:\n"
		"/delete:id\n\n"
		"Пример:\n"
		"/delete:12\n\n"
		"Удаляет запись по id"
	),
	"category": (
		"Формат:\n"
		"/category:название\n\n"
		"Пример:\n"
		"/category:food"
	),
}

def is_only_command(text: str, cmd: str) -> bool:
	return text.strip() == f"/{cmd}"


def get_webapp_keyboard() -> InlineKeyboardMarkup | None:
	if not WEBAPP_URL.startswith("https://"):
		return None

	return InlineKeyboardMarkup(
		inline_keyboard=[
			[
				InlineKeyboardButton(
					text="📊 Открыть финансовый Web App",
					web_app=WebAppInfo(url=WEBAPP_URL),
				)
			]
		]
	)

def parse_args(text: str):
	parts = text.split(":")

	if len(parts) < 3:
		raise ValueError(
			"Формат: /profit:сумма:валюта[:категория][:дд/мм/гггг][:описание]"
		)

	amount = float(parts[1])
	currency = parts[2]

	category: str | None = None
	record_date: date | None = None
	description: str | None = None

	if len(parts) >= 4 and parts[3]:
		category = parts[3]

	if len(parts) >= 5 and parts[4]:
		try:
			record_date = datetime.strptime(parts[4], "%d/%m/%Y").date()
		except ValueError:
			raise ValueError("Неверный формат даты. Используй ДД/ММ/ГГГГ")

	if len(parts) >= 6 and parts[5]:
		description = parts[5]

	return amount, currency, category, record_date, description


def parse_stat_args(text: str):
	# /stat
	# /stat:month:02/2026
	# /stat:year:2027
	parts = text.split(":")
	if len(parts) == 1:
		return None, None

	if parts[1] == "month":
		m, y = parts[2].split("/")
		return int(y), int(m)

	if parts[1] == "year":
		return int(parts[2]), None

	return None, None


# ---------- COMMANDS ----------
@dp.message(F.text == "/start")
async def start(message: Message):
	text = (
		"👋 Бот учёта доходов и расходов\n\n"

		"📌 Основные команды:\n"
		"/profit:сумма:валюта[:категория][:дд/мм/гггг][:описание]\n"
		"  ➜ добавить доход\n"
		"  пример:\n"
		"  /profit:100:EUR\n"
		"  /profit:100:EUR:salary\n"
		"  /profit:100:EUR:salary:10/02/2026\n"
		"  /profit:100:EUR:salary:10/02/2026:January\n\n"

		"/consum:сумма:валюта[:категория][:дд/мм/гггг][:описание]\n"
		"  ➜ добавить расход\n"
		"  пример:\n"
		"  /consum:15.5:EUR:food\n"
		"  /consum:15.5:EUR:food:01/02/2026:pizza\n\n"

		"📊 Статистика:\n"
		"/stat\n"
		"  ➜ общая статистика (по всем валютам)\n\n"

		"/stat:month:MM/YYYY\n"
		"  ➜ статистика за месяц\n"
		"  пример: /stat:month:02/2026\n\n"

		"/stat:year:YYYY\n"
		"  ➜ статистика за год\n"
		"  пример: /stat:year:2027\n\n"

		"📂 Категории:\n"
		"/categories\n"
		"  ➜ список категорий\n\n"

		"/category:название\n"
		"  ➜ операции по категории\n"
		"  пример: /category:food\n\n"

		"✏️ Редактирование:\n"
		"/edit:id:поле:значение\n"
		"  ➜ изменить запись\n"
		"  пример: /edit:12:amount:120\n\n"

		"❌ Удаление:\n"
		"/delete:id\n"
		"  ➜ удалить запись\n"
		"  пример: /delete:12\n\n"

		"📄 Экспорт:\n"
		"/doc\n"
		"  ➜ Excel-отчёт\n\n"

		"ℹ️ Примечания:\n"
		"• дата опциональна, формат: ДД/ММ/ГГГГ\n"
		"• если дата не указана — используется сегодняшняя\n"
		"• поддержка нескольких валют\n"
		"• данные видишь только ты"
	)

	if get_webapp_keyboard():
		text = "📊 Открой финансовый Web App кнопкой ниже.\n\n" + text
	else:
		text = (
			"Web App пока не настроен: администратору нужно задать публичный "
			"HTTPS URL в WEBAPP_URL.\n\n" + text
		)

	await message.answer(text, reply_markup=get_webapp_keyboard())



@dp.message(F.text.startswith("/profit"))
async def profit(message: Message):
	if is_only_command(message.text, "profit"):
		await message.answer(HELP_TEXTS["profit"])
		return

	try:
		user_id = message.from_user.id
		amount, currency, category, record_date, description = parse_args(message.text)
		add_record(
			user_id,
			"profit",
			amount,
			currency,
			category,
			description,
			record_date,
		)
		await message.answer("Доход сохранён")
	except ValueError as e:
		await message.answer(str(e))


@dp.message(F.text.startswith("/consum"))
async def consum(message: Message):
	if is_only_command(message.text, "consum"):
		await message.answer(HELP_TEXTS["consum"])
		return

	try:
		user_id = message.from_user.id
		amount, currency, category, record_date, description = parse_args(message.text)
		add_record(
			user_id,
			"consum",
			amount,
			currency,
			category,
			description,
			record_date,
		)
		await message.answer("Расход сохранён")
	except ValueError as e:
		await message.answer(str(e))

@dp.message(F.text.startswith("/stat"))
async def stat(message: Message):

	user_id = message.from_user.id
	year, month = parse_stat_args(message.text)

	income_rows, expense_rows, by_cat = get_stats(user_id, year, month)

	income = {c: s for c, s in income_rows}
	expense = {c: s for c, s in expense_rows}

	currencies = sorted(set(income) | set(expense))

	title = "Статистика"
	if year and month:
		title += f" за {month:02d}/{year}"
	elif year:
		title += f" за {year}"

	lines = [title, ""]

	# ---- итоги по валютам ----
	for cur in currencies:
		inc = income.get(cur, 0)
		exp = expense.get(cur, 0)
		bal = inc - exp

		lines.extend([
			f"Валюта: {cur}",
			f"  Доходы:  {inc:.2f}",
			f"  Расходы: {exp:.2f}",
			f"  Баланс:  {bal:.2f}",
			"",
		])

	# ---- по категориям ----
	if by_cat:
		lines.append("По категориям:")
		for cat, t, cur, s in by_cat:
			lines.append(f"{cat} | {t} | {cur}: {s:.2f}")

	await message.answer("\n".join(lines))


@dp.message(F.text.startswith("/categories"))
async def categories(message: Message):
	user_id = message.from_user.id
	cats = get_categories(user_id)
	await message.answer("\n".join(cats) if cats else "Категорий нет")


@dp.message(F.text.startswith("/category"))
async def category(message: Message):
	user_id = message.from_user.id
	name = message.text.split(":", 1)[1]

	rows = get_by_category(user_id, name)
	if not rows:
		await message.answer("Пусто")
		return

	lines = [
		f"#{r.id} | {r.type} {r.amount} {r.currency} | {r.date.strftime('%d/%m/%Y')} | {r.description or ''}"
		for r in rows
	]

	await message.answer("\n".join(lines))

@dp.message(F.text.startswith("/edit"))
async def edit(message: Message):
	parts = message.text.split(":", 3)

	if len(parts) < 4:
		await message.answer(
			"Формат:\n"
			"/edit:id:поле:значение\n\n"
			"Поля:\n"
			"amount, currency, category, date, description\n\n"
			"Пример:\n"
			"/edit:12:amount:120"
		)
		return

	try:
		user_id = message.from_user.id
		record_id = int(parts[1])
		field = parts[2]
		value = parts[3]

		ok = update_record(user_id, record_id, field, value)

		if not ok:
			await message.answer("Запись не найдена")
			return

		await message.answer("Запись обновлена")

	except ValueError as e:
		await message.answer(str(e))

@dp.message(F.text.startswith("/delete"))
async def delete(message: Message):
	parts = message.text.split(":", 1)

	if len(parts) != 2 or not parts[1].isdigit():
		await message.answer(
			"Формат:\n"
			"/delete:id\n\n"
			"Пример:\n"
			"/delete:12"
		)
		return

	user_id = message.from_user.id
	record_id = int(parts[1])

	ok = delete_record(user_id, record_id)

	if not ok:
		await message.answer("Запись не найдена")
		return

	await message.answer("Запись удалена")

@dp.message(F.text.startswith("/doc"))
async def doc(message: Message):
	user_id = message.from_user.id
	records = get_records(user_id)

	EXPORT_DIR = Path.home() / ".bot_pi" / "exports"
	EXPORT_DIR.mkdir(parents=True, exist_ok=True)

	path = EXPORT_DIR / f"finance_{user_id}.xlsx"

	if not records:
		await message.answer("Нет данных")
		return

	df = pd.DataFrame(
		[
			{
				"type": r.type,
				"amount": r.amount,
				"currency": r.currency,
				"category": r.category,
				"description": r.description,
				"date": r.date.isoformat(),
			}
			for r in records
		]
	)


	with pd.ExcelWriter(path, engine="openpyxl") as writer:
		sheet = "Отчёт"
		row = 0

		def write_block(title, kind):
			nonlocal row
			block = df[df["type"] == kind].copy()
			if block.empty:
				return {}

			block = block.rename(
				{
					"amount": "Количество",
					"currency": "Валюта",
					"category": "Категория",
					"description": "Описание",
					"date": "Дата",
				},
				axis="columns",
			)

			pd.DataFrame([[title]]).to_excel(
				writer, sheet_name=sheet, startrow=row, index=False, header=False
			)
			row += 1

			block[["Количество", "Валюта", "Категория", "Описание", "Дата"]].to_excel(
				writer, sheet_name=sheet, startrow=row, index=False
			)
			row += len(block) + 1

			totals = block.groupby("Валюта")["Количество"].sum().to_dict()
			for cur, val in totals.items():
				pd.DataFrame([["Итог:", val, cur]]).to_excel(
					writer, sheet_name=sheet, startrow=row, index=False, header=False
				)
				row += 1

			row += 1
			return totals

		income = write_block("ДОХОДЫ", "profit")
		expense = write_block("РАСХОДЫ", "consum")

		pd.DataFrame([["ВЕСЬ ИТОГ"]]).to_excel(
			writer, sheet_name=sheet, startrow=row, index=False, header=False
		)
		row += 1

		merged = {}
		for k, v in income.items():
			merged[k] = merged.get(k, 0) + v
		for k, v in expense.items():
			merged[k] = merged.get(k, 0) - v

		result = pd.DataFrame([merged])
		result.insert(0, "Весь итог:", "")
		result.to_excel(writer, sheet_name=sheet, startrow=row, index=False)

	await message.answer_document(FSInputFile(path))


# ---------- MAIN ----------

async def main():
	init_db()
	if WEBAPP_URL.startswith("https://"):
		await bot.set_chat_menu_button(
			menu_button=MenuButtonWebApp(
				text="Финансы",
				web_app=WebAppInfo(url=WEBAPP_URL),
			)
		)
	server = uvicorn.Server(
		uvicorn.Config(
			web_app,
			host=os.getenv("HOST", "0.0.0.0"),
			port=int(os.getenv("PORT", "8080")),
			log_level="info",
		)
	)

	tasks = [
		asyncio.create_task(dp.start_polling(bot, handle_signals=False)),
		asyncio.create_task(server.serve()),
	]
	try:
		done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
		for task in pending:
			task.cancel()
		for task in done:
			task.result()
	finally:
		for task in tasks:
			if not task.done():
				task.cancel()
		await asyncio.gather(*tasks, return_exceptions=True)
		await bot.session.close()


if __name__ == "__main__":
	asyncio.run(main())
