"""Eligible bank cash for LYQD surplus — LYQD Bank Account + LYQD Bank Balance."""

from __future__ import annotations

from typing import Any

import frappe
from frappe.utils import add_days, flt, getdate, today


def is_credit_facility(account_type: str | None) -> bool:
	"""Cash Credit / Overdraft — drawn balances reduce free cash; unused limit does not."""
	t = (account_type or "").strip().lower()
	return t in {"cash credit", "overdraft", "cc", "od"}


def default_bank_statement_as_of() -> str:
	"""Morning liquidity planning uses T-1 statement balances (prior calendar day)."""
	return str(getdate(add_days(today(), -1)))


def get_policy_selected_bank_accounts(company: str) -> list[str] | None:
	"""Return selected LYQD Bank Account names from Company Policy tab, or None if all apply."""
	if not company or not frappe.db.exists("LYQD Company", company):
		return None
	selected = frappe.get_all(
		"LYQD Policy Bank Account",
		filters={"parent": company, "parenttype": "LYQD Company"},
		pluck="bank_account",
	)
	return selected or None


def get_company_bank_accounts(
	company: str,
	selected: list[str] | None = None,
) -> list[dict[str, Any]]:
	"""Active LYQD Bank Accounts for a company (optionally filtered by policy)."""
	filters: dict[str, Any] = {
		"company": company,
		"is_active": 1,
	}
	if selected:
		filters["name"] = ("in", selected)

	rows = frappe.get_all(
		"LYQD Bank Account",
		filters=filters,
		fields=[
			"name",
			"account_name",
			"bank",
			"is_default",
			"account_type",
			"credit_limit",
			"bank_account_no",
			"company",
			"currency",
			"books_bank_account",
		],
		order_by="is_default desc, account_name asc",
	)
	books_source = frappe.db.get_value("LYQD Company", company, "books_source") or "Manual"
	books_company = frappe.db.get_value("LYQD Company", company, "books_company") or company
	for row in rows:
		row["account"] = None
		row["account_currency"] = row.get("currency")
		row["books_source"] = books_source
		row["books_company"] = books_company
		row["remote_bank_account"] = row.get("books_bank_account")
	return rows


def get_statement_balance(bank_account: str, as_of: str | None = None) -> dict[str, Any]:
	"""Latest LYQD Bank Balance on or before as_of (defaults to T-1)."""
	as_of = str(getdate(as_of or default_bank_statement_as_of()))
	rows = frappe.get_all(
		"LYQD Bank Balance",
		filters={"bank_account": bank_account, "date": ("<=", as_of)},
		fields=["balance", "date"],
		order_by="date desc",
		limit=1,
	)
	if not rows:
		return {"balance": 0.0, "balance_date": None, "as_of": as_of}
	return {
		"balance": flt(rows[0].balance),
		"balance_date": rows[0].date,
		"as_of": as_of,
	}


def get_latest_bank_account_balance(bank_account: str, as_of: str | None = None) -> float | None:
	return flt(get_statement_balance(bank_account, as_of)["balance"])


def set_statement_balance(
	bank_account: str, balance: float, as_of: str | None = None
) -> dict[str, Any]:
	"""Upsert LYQD Bank Balance for a bank account (default date = T-1)."""
	as_of_d = getdate(as_of or default_bank_statement_as_of())
	existing = frappe.db.exists(
		"LYQD Bank Balance", {"bank_account": bank_account, "date": as_of_d}
	)
	company = frappe.db.get_value("LYQD Bank Account", bank_account, "company")
	if existing:
		doc = frappe.get_doc("LYQD Bank Balance", existing)
		doc.balance = flt(balance)
		doc.save(ignore_permissions=True)
		name = doc.name
	else:
		doc = frappe.get_doc(
			{
				"doctype": "LYQD Bank Balance",
				"bank_account": bank_account,
				"company": company,
				"date": as_of_d,
				"balance": flt(balance),
			}
		)
		doc.insert(ignore_permissions=True)
		name = doc.name
	return {
		"bank_account": bank_account,
		"date": str(as_of_d),
		"balance": flt(balance),
		"name": name,
		"source": "lyqd_bank_balance",
	}


# Back-compat alias used by older call sites
set_statement_balance_local_only = set_statement_balance


def resolve_bank_account_cash(
	bank_account_row: dict[str, Any],
	company: str,
	as_of: str | None = None,
) -> dict[str, Any]:
	name = bank_account_row["name"]
	stmt = get_statement_balance(name, as_of)
	# Balances are entered in LYQD (company free-cash terms) — no FX conversion.
	return {
		"bank_account": name,
		"name": name,
		"account_name": bank_account_row.get("account_name"),
		"account": bank_account_row.get("account"),
		"gl_account": bank_account_row.get("account"),
		"bank": bank_account_row.get("bank"),
		"is_default": bank_account_row.get("is_default"),
		"account_type": bank_account_row.get("account_type"),
		"credit_limit": (
			flt(bank_account_row.get("credit_limit"))
			if is_credit_facility(bank_account_row.get("account_type"))
			else 0.0
		),
		"bank_account_no": bank_account_row.get("bank_account_no"),
		"currency": bank_account_row.get("currency") or bank_account_row.get("account_currency"),
		"account_currency": bank_account_row.get("account_currency")
		or bank_account_row.get("currency"),
		"balance": flt(stmt["balance"]),
		"balance_date": stmt.get("balance_date"),
		"source": "Bank Balance",
		"books_source": bank_account_row.get("books_source") or "Manual",
		"books_company": bank_account_row.get("books_company") or company,
		"remote_bank_account": bank_account_row.get("remote_bank_account")
		or bank_account_row.get("books_bank_account"),
	}


def get_eligible_bank_cash(company: str, as_of: str | None = None) -> dict[str, Any]:
	"""Sum eligible company bank cash from local LYQD Bank Account + LYQD Bank Balance only.

	Defaults to T-1 (prior calendar day) — morning planning is based on yesterday's
	statement. Never reads balances from Other Site / remote ERPNext.
	"""
	from lyqd.recommendations.settings import get_integration_settings

	selected = get_policy_selected_bank_accounts(company)
	as_of_s = str(getdate(as_of or default_bank_statement_as_of()))
	settings = get_integration_settings(company)
	books_source = settings.get("books_source") or "Manual"
	books_company = settings.get("remote_company") or company

	accounts = get_company_bank_accounts(company, selected=selected)
	rows = []
	total = 0.0
	cc_limit_total = 0.0
	for ba in accounts:
		row = resolve_bank_account_cash(ba, company, as_of_s)
		rows.append(row)
		total += flt(row["balance"])
		cc_limit_total += flt(row.get("credit_limit"))

	return {
		"company": company,
		"books_company": books_company,
		"books_source": books_source,
		"remote_site_url": settings.get("remote_site_url") or "",
		"as_of": as_of_s,
		"total": flt(total),
		"cc_limit_total": flt(cc_limit_total),
		"accounts": rows,
		"selection": "policy" if selected else "all_company_accounts",
		"selected_bank_accounts": selected or [],
		"balance_source": "lyqd",
		# Manual / This Site: add locally (This Site also mirrors ERPNext Bank Account). Other Site: mirrored only.
		"can_add_banks": books_source != "Other Site",
		"message": None,
		"mirrored": None,
	}


def create_company_bank_account(
	company: str,
	account_name: str,
	bank: str | None = None,
	parent_account: str | None = None,
	opening_balance: float = 0.0,
	add_to_policy: bool = True,
	account_type: str | None = None,
	is_default: bool = False,
	bank_account_no: str | None = None,
	credit_limit: float | None = None,
	allow_when_remote: bool = False,
) -> dict[str, Any]:
	"""
	Create a LYQD Bank Account (no Chart of Accounts).

	``parent_account`` is ignored (legacy ERPNext CoA arg).
	When Other Site is on, manual Add is blocked unless allow_when_remote (mirror path).
	"""
	_ = parent_account
	from lyqd.recommendations.settings import get_integration_settings, is_remote_source

	company = company or _default_lyqd_company()
	if is_remote_source(company) and not allow_when_remote:
		url = get_integration_settings(company).get("remote_site_url") or frappe._(
			"the remote site"
		)
		frappe.throw(
			frappe._(
				"Bank accounts are mirrored from {0}. Add company Bank Accounts there, then reconnect / reload."
			).format(url)
		)

	if not company:
		frappe.throw(frappe._("Company is required"))
	if not frappe.db.exists("LYQD Company", company):
		frappe.throw(frappe._("LYQD Company {0} not found").format(company))

	account_name = (account_name or "").strip()
	if not account_name:
		frappe.throw(frappe._("Account name is required"))

	limit = flt(credit_limit) if is_credit_facility(account_type) else 0.0

	existing = frappe.db.get_value(
		"LYQD Bank Account",
		{"company": company, "account_name": account_name},
		"name",
	)
	created = False
	if existing:
		ba_name = existing
		if credit_limit is not None and is_credit_facility(account_type):
			doc = frappe.get_doc("LYQD Bank Account", ba_name)
			doc.credit_limit = limit
			if account_type:
				doc.account_type = account_type
			doc.save(ignore_permissions=True)
	else:
		doc = frappe.get_doc(
			{
				"doctype": "LYQD Bank Account",
				"company": company,
				"account_name": account_name,
				"bank": (bank or "").strip() or None,
				"account_type": account_type or None,
				"credit_limit": limit,
				"is_default": 1 if is_default else 0,
				"bank_account_no": bank_account_no or None,
				"is_active": 1,
			}
		)
		doc.insert(ignore_permissions=True)
		ba_name = doc.name
		created = True

	if flt(opening_balance):
		set_statement_balance(ba_name, flt(opening_balance), today())

	if add_to_policy and frappe.db.exists("LYQD Company", company):
		co = frappe.get_doc("LYQD Company", company)
		if ba_name not in [r.bank_account for r in (co.eligible_bank_accounts or [])]:
			co.append(
				"eligible_bank_accounts",
				{"bank_account": ba_name, "account_name": account_name},
			)
			co.save(ignore_permissions=True)

	return {
		"bank_account": ba_name,
		"gl_account": None,
		"account_name": account_name,
		"company": company,
		"bank": bank,
		"created_gl_account": False,
		"created_bank_account": created,
	}


def update_bank_account_meta(
	bank_account: str,
	account_type: str | None = None,
	credit_limit: float | None = None,
) -> dict[str, Any]:
	"""Update local LYQD facility fields (type / sanctioned limit).

	Safe for mirrored ERPNext banks — never writes back to books. Remirror does not
	overwrite these once set on an existing local row.
	"""
	if not bank_account or not frappe.db.exists("LYQD Bank Account", bank_account):
		frappe.throw(frappe._("Bank account not found"))
	doc = frappe.get_doc("LYQD Bank Account", bank_account)
	if account_type is not None:
		doc.account_type = (account_type or "").strip() or None
	if credit_limit is not None:
		if not is_credit_facility(doc.account_type):
			frappe.throw(
				frappe._(
					"Set Account Type to Cash Credit or Overdraft before entering a Credit Limit"
				)
			)
		doc.credit_limit = max(0.0, flt(credit_limit))
	doc.save(ignore_permissions=True)
	return {
		"bank_account": doc.name,
		"account_type": doc.account_type,
		"credit_limit": flt(doc.credit_limit),
	}


def update_bank_account_credit_limit(
	bank_account: str,
	credit_limit: float | None = None,
) -> dict[str, Any]:
	"""Set sanctioned CC/OD limit on a LYQD Bank Account (local only)."""
	return update_bank_account_meta(bank_account, credit_limit=credit_limit)


def suggest_remote_bank_balance(
	bank_account: str,
	as_of: str | None = None,
) -> dict[str, Any]:
	"""Suggest a statement balance from remote ERPNext for the Cash page dialog.

	Never writes remote. Returns a local-only suggestion the user can apply, or a
	hint to maintain Bank Account Balance on ERPNext when missing.
	"""
	from lyqd.cash.remote_banks import get_remote_statement_balance, remote_has_doctype
	from lyqd.recommendations.remote import get_remote_client
	from lyqd.recommendations.settings import get_integration_settings, is_remote_source

	if not bank_account or not frappe.db.exists("LYQD Bank Account", bank_account):
		frappe.throw(frappe._("Bank account not found"))

	ba = frappe.db.get_value(
		"LYQD Bank Account",
		bank_account,
		["name", "company", "account_name", "books_bank_account"],
		as_dict=True,
	)
	company = ba.company
	as_of_s = str(getdate(as_of or default_bank_statement_as_of()))
	local = get_statement_balance(bank_account, as_of_s)
	settings = get_integration_settings(company)
	books_source = settings.get("books_source") or "Manual"
	remote_url = settings.get("remote_site_url") or ""

	base = {
		"bank_account": bank_account,
		"account_name": ba.account_name,
		"company": company,
		"as_of": as_of_s,
		"books_source": books_source,
		"remote_site_url": remote_url,
		"remote_bank_account": ba.books_bank_account,
		"local_balance": flt(local.get("balance")),
		"local_balance_date": local.get("balance_date"),
		"available": False,
		"doctype_exists": None,
		"found": False,
		"balance": None,
		"balance_date": None,
		"differs": False,
		"message": None,
		"action_hint": None,
	}

	if not is_remote_source(company):
		base["message"] = frappe._(
			"Books are not linked to a remote ERPNext site. Enter the statement balance here."
		)
		return base

	if not ba.books_bank_account:
		base["message"] = frappe._(
			"This LYQD bank account is not linked to a remote Bank Account. Remirror banks from Settings, then try again."
		)
		base["action_hint"] = "relink"
		return base

	try:
		client, _books = get_remote_client(company)
	except Exception as e:
		base["message"] = frappe._("Could not reach remote books: {0}").format(str(e))
		base["action_hint"] = "reconnect"
		return base

	if not remote_has_doctype(client, "Bank Account Balance"):
		base["doctype_exists"] = False
		base["message"] = frappe._(
			"Remote ERPNext does not expose Bank Account Balance (Banking). "
			"Install/enable Banking there, or enter the closing balance in LYQD manually."
		)
		base["action_hint"] = "update_erpnext"
		return base

	base["doctype_exists"] = True
	try:
		remote = get_remote_statement_balance(client, ba.books_bank_account, as_of_s)
	except Exception as e:
		base["message"] = frappe._("Could not read remote Bank Account Balance: {0}").format(
			str(e)
		)
		base["action_hint"] = "update_erpnext"
		return base

	if not remote.get("found"):
		base["found"] = False
		base["message"] = frappe._(
			"No Bank Account Balance on or before {0} for {1} on ERPNext. "
			"Add/update the statement closing there, then apply it here."
		).format(as_of_s, ba.books_bank_account)
		base["action_hint"] = "update_erpnext"
		return base

	remote_bal = flt(remote.get("balance"))
	base.update(
		{
			"available": True,
			"found": True,
			"balance": remote_bal,
			"balance_date": remote.get("balance_date"),
			"differs": abs(remote_bal - flt(local.get("balance"))) > 0.01,
			"message": frappe._(
				"Books closing on {0}: {1}. Apply to update LYQD’s local statement (remote is not changed)."
			).format(
				remote.get("balance_date") or as_of_s,
				frappe.format_value(remote_bal, {"fieldtype": "Currency"}),
			),
			"action_hint": "apply",
		}
	)
	return base


def _default_lyqd_company() -> str | None:
	from lyqd.setup.permissions import get_user_companies

	companies = get_user_companies()
	if companies:
		return companies[0]
	row = frappe.get_all("LYQD Company", filters={"is_active": 1}, limit=1, pluck="name")
	return row[0] if row else None
