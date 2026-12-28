const telegram = window.Telegram?.WebApp;
const initData = telegram?.initData || "";

const state = {
	records: [],
	categories: [],
	stats: null,
	editingId: null,
	toastTimer: null,
};

const element = (id) => document.getElementById(id);
const periodKind = element("period-kind");
const periodMonth = element("period-month");
const periodYear = element("period-year");
const dialog = element("record-dialog");
const form = element("record-form");

function localDateValue(date = new Date()) {
	const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
	return local.toISOString().slice(0, 10);
}

function formatNumber(amount) {
	return new Intl.NumberFormat("ru-RU", {
		minimumFractionDigits: 2,
		maximumFractionDigits: 2,
	}).format(Number(amount) || 0);
}

function formatMoney(amount, currency) {
	return `${formatNumber(amount)} ${currency}`;
}

function formatDate(value, options = { day: "numeric", month: "short" }) {
	const parsed = new Date(`${value}T12:00:00`);
	return new Intl.DateTimeFormat("ru-RU", options).format(parsed);
}

function periodParams() {
	if (periodKind.value === "month") {
		const [year, month] = periodMonth.value.split("-").map(Number);
		return { year, month };
	}
	if (periodKind.value === "year") return { year: Number(periodYear.value) };
	return {};
}

function periodTitle() {
	if (periodKind.value === "month") {
		const [year, month] = periodMonth.value.split("-").map(Number);
		return new Intl.DateTimeFormat("ru-RU", { month: "long", year: "numeric" }).format(new Date(year, month - 1, 1));
	}
	if (periodKind.value === "year") return String(periodYear.value);
	return "Всё время";
}

async function api(path, options = {}) {
	const headers = new Headers(options.headers || {});
	headers.set("X-Telegram-Init-Data", initData);
	if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
	const response = await fetch(path, { ...options, headers, cache: "no-store" });
	if (!response.ok) {
		let message = "Не удалось выполнить запрос";
		try {
			const payload = await response.json();
			message = payload.detail || message;
		} catch { /* use the default message */ }
		throw new Error(message);
	}
	return response;
}

function renderSummary(rows, targetId, emptyText = "0,00") {
	const target = element(targetId);
	target.replaceChildren();
	if (!rows.length) {
		const span = document.createElement("span");
		span.className = "summary-value";
		span.textContent = `${emptyText} EUR`;
		target.append(span);
		return;
	}
	for (const row of rows) {
		const line = document.createElement("span");
		line.className = "summary-value";
		line.textContent = formatNumber(row.amount);
		const currency = document.createElement("small");
		currency.textContent = row.currency;
		line.append(currency);
		target.append(line);
	}
}

function renderBalance(income, expense) {
	const totals = new Map();
	for (const row of income) totals.set(row.currency, (totals.get(row.currency) || 0) + Number(row.amount));
	for (const row of expense) totals.set(row.currency, (totals.get(row.currency) || 0) - Number(row.amount));
	const target = element("balance-summary");
	target.replaceChildren();
	if (!totals.size) {
		const line = document.createElement("span");
		line.className = "summary-value";
		line.textContent = "0,00 EUR";
		target.append(line);
		return;
	}
	for (const [currency, amount] of [...totals.entries()].sort(([a], [b]) => a.localeCompare(b))) {
		const line = document.createElement("span");
		line.className = `summary-value ${amount >= 0 ? "positive" : "negative"}`;
		line.textContent = formatNumber(amount);
		const unit = document.createElement("small");
		unit.textContent = currency;
		line.append(unit);
		target.append(line);
	}
}

function renderCategories(categoryRows) {
	const target = element("category-list");
	target.replaceChildren();
	const groups = new Map();
	for (const row of categoryRows) {
		if (row.type !== "consum") continue;
		const label = row.category || "Без категории";
		const key = `${label}\u0000${row.currency}`;
		groups.set(key, (groups.get(key) || 0) + Number(row.amount));
	}
	const items = [...groups.entries()]
		.map(([key, amount]) => {
			const [category, currency] = key.split("\u0000");
			return { category, currency, amount };
		})
		.sort((a, b) => b.amount - a.amount)
		.slice(0, 8);
	if (!items.length) {
		const empty = document.createElement("p");
		empty.className = "empty-copy";
		empty.textContent = "За выбранный период расходов по категориям пока нет.";
		target.append(empty);
		return;
	}
	const maxByCurrency = new Map();
	for (const item of items) maxByCurrency.set(item.currency, Math.max(maxByCurrency.get(item.currency) || 0, item.amount));
	for (const item of items) {
		const row = document.createElement("div");
		row.className = "category-item";
		const topline = document.createElement("div");
		topline.className = "category-topline";
		const name = document.createElement("span");
		name.className = "category-name";
		name.textContent = item.category;
		const amount = document.createElement("span");
		amount.className = "category-amount";
		amount.textContent = formatMoney(item.amount, item.currency);
		topline.append(name, amount);
		const track = document.createElement("div");
		track.className = "category-track";
		const fill = document.createElement("div");
		fill.className = "category-fill";
		fill.style.width = `${Math.max(4, (item.amount / maxByCurrency.get(item.currency)) * 100)}%`;
		track.append(fill);
		row.append(topline, track);
		target.append(row);
	}
}

function renderRecords(records) {
	const target = element("record-list");
	target.replaceChildren();
	const sorted = [...records].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id);
	const shown = sorted.slice(0, 100);
	element("list-note").hidden = sorted.length <= shown.length;
	element("list-note").textContent = `Показаны последние ${shown.length} из ${sorted.length} операций.`;
	if (!shown.length) {
		const empty = document.createElement("p");
		empty.className = "empty-copy";
		empty.textContent = "Записей пока нет. Добавь первую операцию.";
		target.append(empty);
		return;
	}
	for (const record of shown) {
		const row = document.createElement("div");
		row.className = "record-row";
		const main = document.createElement("div");
		main.className = "record-main";
		const mark = document.createElement("span");
		mark.className = `record-mark ${record.type === "consum" ? "expense" : "income"}`;
		mark.textContent = record.type === "profit" ? "↗" : "↘";
		const copy = document.createElement("div");
		copy.className = "record-copy";
		const title = document.createElement("span");
		title.className = "record-title";
		title.textContent = record.category || (record.type === "profit" ? "Доход" : "Расход");
		const detail = document.createElement("span");
		detail.className = "record-detail";
		detail.textContent = record.description || (record.type === "profit" ? "Доход" : "Расход");
		copy.append(title, detail);
		main.append(mark, copy);
		const right = document.createElement("div");
		right.className = "record-right";
		const value = document.createElement("span");
		value.className = `record-amount ${record.type === "profit" ? "income" : "expense"}`;
		value.textContent = `${record.type === "profit" ? "+" : "−"}${formatMoney(record.amount, record.currency)}`;
		const date = document.createElement("span");
		date.className = "record-date";
		date.textContent = formatDate(record.date);
		right.append(value, date);
		const actions = document.createElement("div");
		actions.className = "record-actions";
		const edit = document.createElement("button");
		edit.className = "record-action";
		edit.type = "button";
		edit.title = "Редактировать";
		edit.setAttribute("aria-label", "Редактировать операцию");
		edit.textContent = "✎";
		edit.addEventListener("click", () => openEditDialog(record));
		const remove = document.createElement("button");
		remove.className = "record-action delete";
		remove.type = "button";
		remove.title = "Удалить";
		remove.setAttribute("aria-label", "Удалить операцию");
		remove.textContent = "×";
		remove.addEventListener("click", () => deleteOne(record));
		actions.append(edit, remove);
		row.append(main, right, actions);
		target.append(row);
	}
}

function updatePeriodControls() {
	periodMonth.hidden = periodKind.value !== "month";
	periodYear.hidden = periodKind.value !== "year";
	const title = periodTitle();
	element("period-label").textContent = title;
	element("period-inline").textContent = title.toLowerCase();
}

async function refresh() {
	if (!initData) {
		element("telegram-warning").hidden = false;
		element("income-summary").textContent = "Недоступно";
		element("expense-summary").textContent = "Недоступно";
		element("balance-summary").textContent = "Недоступно";
		element("category-list").textContent = "Открой приложение из чата с ботом.";
		element("record-list").textContent = "Открой приложение из чата с ботом.";
		return;
	}

	element("telegram-warning").hidden = true;
	updatePeriodControls();
	const params = new URLSearchParams(periodParams());
	const suffix = params.size ? `?${params}` : "";
	try {
		const [categoriesResponse, recordsResponse, statsResponse] = await Promise.all([
			api("/api/categories"),
			api(`/api/records${suffix}`),
			api(`/api/stats${suffix}`),
		]);
		const [categories, records, stats] = await Promise.all([
			categoriesResponse.json(),
			recordsResponse.json(),
			statsResponse.json(),
		]);
		state.categories = categories;
		state.records = records;
		state.stats = stats;
		renderSummary(stats.income, "income-summary");
		renderSummary(stats.expense, "expense-summary");
		renderBalance(stats.income, stats.expense);
		renderCategories(stats.by_category);
		renderRecords(records);
		fillCategoryOptions(categories);
	} catch (error) {
		if (error.message.includes("Open this app") || error.message.includes("authorization")) {
			element("telegram-warning").hidden = false;
			element("telegram-warning").querySelector("strong").textContent = "Не удалось подтвердить Telegram";
			element("telegram-warning").querySelector("span").textContent = "Закрой Web App и открой его заново через кнопку в чате с ботом.";
		}
		showToast(error.message || "Не удалось загрузить данные");
	}
}

function fillCategoryOptions(categories) {
	const list = element("category-options");
	list.replaceChildren();
	for (const category of categories) {
		const option = document.createElement("option");
		option.value = category;
		list.append(option);
	}
}

function showToast(message) {
	const toast = element("toast");
	toast.textContent = message;
	toast.classList.add("visible");
	clearTimeout(state.toastTimer);
	state.toastTimer = setTimeout(() => toast.classList.remove("visible"), 2800);
}

function setRecordType(type) {
	element("record-type").value = type;
	for (const button of document.querySelectorAll(".type-option")) {
		button.classList.toggle("selected", button.dataset.type === type);
	}
	element("amount-arrow").textContent = type === "profit" ? "+" : "−";
	element("amount-arrow").style.color = type === "profit" ? "var(--green)" : "var(--red)";
}

function openCreateDialog(type = "consum") {
	state.editingId = null;
	form.reset();
	element("dialog-title").textContent = "Добавить запись";
	element("save-record").textContent = "Сохранить запись";
	element("type-switch").hidden = false;
	element("record-date").value = localDateValue();
	element("record-currency").value = "EUR";
	setRecordType(type);
	dialog.showModal();
	setTimeout(() => element("record-amount").focus(), 80);
}

function openEditDialog(record) {
	state.editingId = record.id;
	form.reset();
	element("dialog-title").textContent = "Изменить запись";
	element("save-record").textContent = "Сохранить изменения";
	element("type-switch").hidden = true;
	element("record-type").value = record.type;
	setRecordType(record.type);
	element("record-amount").value = record.amount;
	element("record-currency").value = record.currency;
	element("record-date").value = record.date;
	element("record-category").value = record.category || "";
	element("record-description").value = record.description || "";
	dialog.showModal();
	setTimeout(() => element("record-amount").focus(), 80);
}

async function saveRecord(event) {
	event.preventDefault();
	const payload = {
		amount: Number(element("record-amount").value),
		currency: element("record-currency").value.trim(),
		category: element("record-category").value.trim() || null,
		description: element("record-description").value.trim() || null,
		date: element("record-date").value,
	};
	if (!state.editingId) payload.type = element("record-type").value;
	const saveButton = element("save-record");
	saveButton.disabled = true;
	try {
		if (state.editingId) {
			await api(`/api/records/${state.editingId}`, { method: "PATCH", body: JSON.stringify(payload) });
		} else {
			await api("/api/records", { method: "POST", body: JSON.stringify(payload) });
		}
		dialog.close();
		await refresh();
		showToast(state.editingId ? "Запись обновлена" : "Операция сохранена");
	} catch (error) {
		showToast(error.message || "Не удалось сохранить запись");
	} finally {
		saveButton.disabled = false;
	}
}

function askDelete(record) {
	if (telegram?.showConfirm) {
		return new Promise((resolve) => telegram.showConfirm("Удалить эту операцию?", resolve));
	}
	return Promise.resolve(window.confirm("Удалить эту операцию?"));
}

async function deleteOne(record) {
	if (!(await askDelete(record))) return;
	try {
		await api(`/api/records/${record.id}`, { method: "DELETE" });
		await refresh();
		showToast("Операция удалена");
	} catch (error) {
		showToast(error.message || "Не удалось удалить операцию");
	}
}

async function exportWorkbook() {
	try {
		const response = await api("/api/export.xlsx");
		const url = URL.createObjectURL(await response.blob());
		const link = document.createElement("a");
		link.href = url;
		link.download = "finance.xlsx";
		link.click();
		setTimeout(() => URL.revokeObjectURL(url), 1000);
	} catch (error) {
		showToast(error.message || "Не удалось скачать отчёт");
	}
}

function init() {
	if (telegram) {
		telegram.ready();
		telegram.expand();
	}
	element("today-label").textContent = new Intl.DateTimeFormat("ru-RU", {
		weekday: "long", day: "numeric", month: "long",
	}).format(new Date());
	const now = new Date();
	periodMonth.value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
	periodYear.value = String(now.getFullYear());
	updatePeriodControls();
	periodKind.addEventListener("change", refresh);
	periodMonth.addEventListener("change", refresh);
	periodYear.addEventListener("change", refresh);
	for (const button of document.querySelectorAll(".type-option")) {
		button.addEventListener("click", () => setRecordType(button.dataset.type));
	}
	element("top-add-button").addEventListener("click", () => openCreateDialog());
	element("add-button").addEventListener("click", () => openCreateDialog());
	element("close-dialog").addEventListener("click", () => dialog.close());
	element("cancel-dialog").addEventListener("click", () => dialog.close());
	form.addEventListener("submit", saveRecord);
	element("export-button").addEventListener("click", exportWorkbook);
	refresh();
}

init();
