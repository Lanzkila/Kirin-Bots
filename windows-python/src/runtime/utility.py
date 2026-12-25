"""Utility commands shared by the Python Discord bridge runtime."""
from __future__ import annotations
import ast, asyncio, json, math, secrets, time, urllib.error, urllib.request
from collections import OrderedDict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Callable
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_EXPRESSION_LENGTH = 160
RATE_CACHE_TTL_SECONDS = 900
MAX_RATE_CACHE_SIZE = 100


def format_number(value: float | Decimal) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValueError("Hasil pengiraan tidak sah.") from error
    if not math.isfinite(number):
        raise ValueError("Hasil pengiraan tidak sah atau terlalu besar.")
    return "0" if number == 0 else format(number, ".12g")


def evaluate_expression(expression: str) -> float:
    if not isinstance(expression, str) or not expression.strip() or len(expression) > MAX_EXPRESSION_LENGTH:
        raise ValueError("Masukkan formula matematik yang sah (maksimum 160 aksara).")
    try:
        tree = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError) as error:
        raise ValueError("Formula matematik tidak sah.") from error
    nodes = list(ast.walk(tree))
    if len(nodes) > 64:
        raise ValueError("Formula terlalu panjang.")
    allowed = (ast.Expression, ast.Constant, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load,
               ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow, ast.BitXor, ast.UAdd, ast.USub)
    for node in nodes:
        if not isinstance(node, allowed):
            raise ValueError("Formula mengandungi operasi yang tidak dibenarkan.")
    if any(isinstance(n, ast.Constant) and (isinstance(n.value, bool) or not isinstance(n.value, (int, float))) for n in nodes):
        raise ValueError("Formula hanya menerima nombor.")

    def evaluate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.UnaryOp):
            value = evaluate(node.operand)
            return -value if isinstance(node.op, ast.USub) else value
        if isinstance(node, ast.BinOp):
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Add): result = left + right
            elif isinstance(node.op, ast.Sub): result = left - right
            elif isinstance(node.op, ast.Mult): result = left * right
            elif isinstance(node.op, ast.Div):
                if right == 0: raise ValueError("Tidak boleh bahagi dengan sifar.")
                result = left / right
            elif isinstance(node.op, ast.Mod):
                if right == 0: raise ValueError("Tidak boleh bahagi dengan sifar.")
                result = math.fmod(left, right)
            elif isinstance(node.op, (ast.Pow, ast.BitXor)):
                if abs(right) > 100: raise ValueError("Kuasa terlalu besar.")
                try: result = left ** right
                except (OverflowError, ValueError) as error:
                    raise ValueError("Hasil pengiraan terlalu besar atau tidak sah.") from error
            else: raise ValueError("Operator tidak disokong.")
            if not math.isfinite(result) or abs(result) > 1e100:
                raise ValueError("Hasil pengiraan terlalu besar atau tidak sah.")
            return result
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in {"sqrt", "abs"} or len(node.args) != 1 or node.keywords:
                raise ValueError("Fungsi yang dibenarkan hanya sqrt() dan abs().")
            value = evaluate(node.args[0])
            if node.func.id == "sqrt":
                if value < 0: raise ValueError("Akar kuasa dua tidak menerima nombor negatif.")
                return math.sqrt(value)
            return abs(value)
        raise ValueError("Formula mengandungi operasi yang tidak dibenarkan.")
    return evaluate(tree)


_UNIT_TABLES = {
    "length": {"mm": .001, "cm": .01, "m": 1, "km": 1000, "in": .0254, "ft": .3048, "yd": .9144, "mi": 1609.344},
    "mass": {"mg": .001, "g": 1, "kg": 1000, "t": 1000000, "oz": 28.349523125, "lb": 453.59237},
    "speed": {"m/s": 1, "km/h": 1 / 3.6, "mph": .44704, "knot": .5144444444444445},
}


def convert_unit(category: str, amount: float, from_unit: str, to_unit: str) -> float:
    value = float(amount)
    if not math.isfinite(value): raise ValueError("Jumlah unit mesti nombor yang sah.")
    source, target = str(from_unit or "").strip().lower(), str(to_unit or "").strip().lower()
    if category == "temperature":
        if source not in {"c", "f", "k"} or target not in {"c", "f", "k"}:
            raise ValueError("Suhu menggunakan unit C, F atau K.")
        celsius = value if source == "c" else (value - 32) * 5 / 9 if source == "f" else value - 273.15
        result = celsius if target == "c" else celsius * 9 / 5 + 32 if target == "f" else celsius + 273.15
        if (source == "k" and value < 0) or (target == "k" and result < 0):
            raise ValueError("Suhu tidak boleh berada di bawah sifar mutlak.")
        return result
    table = _UNIT_TABLES.get(category)
    if table is None or source not in table or target not in table:
        raise ValueError("Unit tidak sepadan dengan kategori yang dipilih.")
    return value * table[source] / table[target]


def calculate_percentage(operation: str, percentage: float, amount: float) -> float:
    rate, value = float(percentage), float(amount)
    if not math.isfinite(rate) or rate < 0 or rate > 1_000_000 or not math.isfinite(value):
        raise ValueError("Nilai peratus atau jumlah tidak sah.")
    if operation == "of":
        result = value * rate / 100
    elif operation == "increase":
        result = value * (1 + rate / 100)
    elif operation == "decrease":
        result = value * (1 - rate / 100)
    else:
        raise ValueError("Operasi peratus tidak dikenali.")
    if not math.isfinite(result):
        raise ValueError("Hasil peratus terlalu besar atau tidak sah.")
    return float(format(result, ".12g"))


def calculate_bmi(weight_kg: float, height_cm: float) -> tuple[float, str]:
    weight, height = float(weight_kg), float(height_cm) / 100
    if not math.isfinite(weight) or not math.isfinite(height) or weight <= 0 or weight > 500 or not .3 <= height <= 3:
        raise ValueError("Berat mesti 0–500 kg dan tinggi 30–300 cm.")
    bmi = weight / (height * height)
    category = "Kurang berat" if bmi < 18.5 else "Julat normal" if bmi < 25 else "Berlebihan berat" if bmi < 30 else "Obesiti"
    return bmi, category


def convert_time(timezone_name: str, date_time: str | None = None, *, now: datetime | None = None) -> str:
    name = str(timezone_name or "").strip()
    if not name or len(name) > 64: raise ValueError("Masukkan zon masa IANA, contoh Asia/Kuala_Lumpur.")
    try: zone = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error: raise ValueError("Zon masa IANA tidak dikenali.") from error
    if date_time:
        try: instant = datetime.fromisoformat(str(date_time).strip().replace("Z", "+00:00"))
        except ValueError as error: raise ValueError("Format datetime tidak sah.") from error
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("Datetime mesti mempunyai UTC offset, contoh 2026-12-25T18:30:00+08:00.")
    else:
        instant = now or datetime.now(timezone.utc)
        if instant.tzinfo is None: raise ValueError("Masa semasa mesti mempunyai zon waktu.")
    local = instant.astimezone(zone)
    offset = local.utcoffset()
    if offset is None:
        raise ValueError("Offset zon masa tidak tersedia.")
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    absolute_minutes = abs(total_minutes)
    offset_text = "UTC" + sign + f"{absolute_minutes // 60:02d}:{absolute_minutes % 60:02d}"
    return local.strftime("%Y-%m-%d %H:%M:%S") + " " + name + " (" + offset_text + ")"


def random_result(mode: str, minimum: int | None = None, maximum: int | None = None) -> str:
    if mode == "coin": return secrets.choice(("Heads", "Tails"))
    if mode == "dice": return str(secrets.randbelow(6) + 1)
    if mode != "number": raise ValueError("Jenis rawak mesti number, dice atau coin.")
    low, high = (1 if minimum is None else int(minimum)), (100 if maximum is None else int(maximum))
    if low > high or low < -1_000_000 or high > 1_000_000:
        raise ValueError("Julat nombor mesti integer antara -1,000,000 hingga 1,000,000 dan minimum tidak melebihi maksimum.")
    return str(low + secrets.randbelow(high - low + 1))


def _fetch_currency_rate(base: str, quote: str) -> dict[str, Any]:
    url = f"https://api.frankfurter.dev/v2/rate/{base.lower()}/{quote.lower()}"
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "Kirin-Bots-Utility/1.0"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response: payload = response.read(65536)
    except urllib.error.HTTPError as error:
        try: details = json.loads(error.read(16384).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError): details = {}
        raise ValueError(str(details.get("message") or "Kadar mata wang tidak tersedia untuk pasangan itu.")) from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ValueError("Sumber kadar mata wang tidak dapat dicapai. Cuba semula kemudian.") from error
    try: data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error: raise ValueError("Respons kadar mata wang tidak sah.") from error
    if not isinstance(data, dict): raise ValueError("Respons kadar mata wang tidak sah.")
    return data


class CurrencyRateClient:
    """Small async wrapper with bounded in-memory TTL cache."""
    def __init__(self, fetcher: Callable[[str, str], dict[str, Any]] | None = None, *,
                 clock: Callable[[], float] = time.monotonic, ttl_seconds: int = RATE_CACHE_TTL_SECONDS,
                 max_cache_size: int = MAX_RATE_CACHE_SIZE) -> None:
        self._fetcher = fetcher or _fetch_currency_rate
        self._clock, self._ttl = clock, max(1, int(ttl_seconds))
        self._max_cache_size = max(1, int(max_cache_size))
        self._cache: OrderedDict[tuple[str, str], tuple[float, dict[str, Any]]] = OrderedDict()
        self._lock = asyncio.Lock()

    async def get_rate(self, base_input: str, quote_input: str) -> dict[str, Any]:
        base, quote = str(base_input or "").strip().upper(), str(quote_input or "").strip().upper()
        if len(base) != 3 or len(quote) != 3 or not base.isascii() or not quote.isascii() or not base.isalpha() or not quote.isalpha():
            raise ValueError("Gunakan kod mata wang ISO 4217 tiga huruf, contoh USD dan MYR.")
        if base == quote: return {"base": base, "quote": quote, "rate": 1.0, "date": "Kadar sama mata wang"}
        key = (base, quote)
        async with self._lock:
            cached = self._cache.get(key)
            if cached and cached[0] > self._clock():
                self._cache.move_to_end(key)
                return dict(cached[1])
            data = await asyncio.to_thread(self._fetcher, base, quote)
            if data.get("base") != base or data.get("quote") != quote or not isinstance(data.get("date"), str):
                raise ValueError("Respons kadar mata wang tidak sah.")
            try: rate = float(data.get("rate"))
            except (TypeError, ValueError, OverflowError) as error: raise ValueError("Respons kadar mata wang tidak sah.") from error
            if not math.isfinite(rate) or rate <= 0: raise ValueError("Respons kadar mata wang tidak sah.")
            result = {"base": base, "quote": quote, "rate": rate, "date": data["date"]}
            self._cache[key] = (self._clock() + self._ttl, result)
            self._cache.move_to_end(key)
            while len(self._cache) > self._max_cache_size: self._cache.popitem(last=False)
            return dict(result)


_currency_rates = CurrencyRateClient()


async def run_utility(subcommand: str, options: dict[str, Any], currency_client: CurrencyRateClient | None = None) -> dict[str, Any]:
    if subcommand == "calc":
        result = evaluate_expression(options.get("expression", ""))
        expression = str(options["expression"]).replace(chr(96), "'")
        return {"title": "Calculator", "description": chr(96) + expression + chr(96), "fields": [("Result", f"**{format_number(result)}**", True)]}
    if subcommand == "currency":
        amount = Decimal(str(options.get("amount")))
        if not amount.is_finite() or amount <= 0 or amount > Decimal("1000000000000"):
            raise ValueError("Jumlah mesti lebih daripada 0 dan tidak melebihi 1 trilion.")
        base, quote = str(options.get("base") or "").upper(), str(options.get("quote") or "").upper()
        rate = await (currency_client or _currency_rates).get_rate(base, quote)
        converted = (amount * Decimal(str(rate["rate"]))).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return {
            "title": "Currency Converter",
            "description": f"{amount:,.2f} {rate['base']} → **{converted:,.2f} {rate['quote']}**",
            "fields": [
                ("Rate", f"1 {rate['base']} = {format_number(rate['rate'])} {rate['quote']}", True),
                ("Rate date", rate["date"], True),
                ("Source", "Frankfurter reference rates", True),
            ],
        }
    if subcommand == "unit":
        result = convert_unit(options["category"], options["amount"], options["from_unit"], options["to_unit"])
        return {"title": "Unit Converter", "description": f"{format_number(float(options['amount']))} {options['from_unit']} = **{format_number(result)} {options['to_unit']}**",
                "fields": [("Category", str(options["category"]).upper(), True)]}
    if subcommand == "percent":
        result = calculate_percentage(options["operation"], options["percentage"], options["amount"])
        wording = "peratus daripada" if options["operation"] == "of" else "selepas kenaikan" if options["operation"] == "increase" else "selepas pengurangan"
        return {"title": "Percentage Calculator", "description": f"{format_number(float(options['percentage']))}% {wording} {format_number(float(options['amount']))}",
                "fields": [("Result", f"**{format_number(result)}**", True)]}
    if subcommand == "time":
        return {"title": "Time Zone Converter", "description": convert_time(options["timezone"], options.get("datetime")),
                "fields": [("Time zone", options["timezone"], True), ("Input", options.get("datetime") or "Current time", True)]}
    if subcommand == "bmi":
        bmi, category = calculate_bmi(options["weight_kg"], options["height_cm"])
        return {"title": "BMI Calculator", "description": f"BMI: **{format_number(bmi)}**",
                "fields": [("Adult reference category", category, True),
                           ("Weight / Height", f"{format_number(float(options['weight_kg']))} kg / {format_number(float(options['height_cm']))} cm", True)]}
    if subcommand == "random":
        result = random_result(options["mode"], options.get("minimum"), options.get("maximum"))
        return {"title": "Random Generator", "description": f"**{result}**", "fields": [("Mode", options["mode"].upper(), True)]}
    raise ValueError("Utility tidak dikenali. Gunakan /utility untuk melihat fungsi tersedia.")


async def _respond_utility(ctx: Any, payload: dict[str, Any], discord_module: Any = None) -> None:
    is_app = bool(getattr(ctx, "is_app", False))
    if discord_module is None:
        details = "\n".join(f"{name}: {value}" for name, value, _inline in payload["fields"])
        message = f"**{payload['title']}**\n{payload['description']}" + ("\n" + details if details else "")
        await ctx.respond(message, ephemeral=is_app)
        return
    embed = discord_module.Embed(title=payload["title"], description=payload["description"], color=0x5865F2)
    for name, value, inline in payload["fields"]: embed.add_field(name=name, value=value, inline=inline)
    embed.set_footer(text="Kirin-Bots • Utility Tools")
    embed.timestamp = datetime.now(timezone.utc)
    await ctx.respond(embed=embed, ephemeral=is_app)


def register_utility_commands(bot: Any, bridge: Any, *, discord_module: Any = None) -> None:
    @bot.bridge_group(name="utility", description="Calculator, currency dan alat pengiraan", invoke_without_command=True)
    @bridge.map_to("help")
    async def utility_help(ctx: Any) -> None:
        await _respond_utility(ctx, {"title": "Kirin Utility",
            "description": "Gunakan subcommand **calc**, **currency**, **unit**, **percent**, **time**, **bmi** atau **random**.",
            "fields": [("Calculator", "/utility calc expression", True), ("Currency", "/utility currency amount base quote", True),
                       ("Unit", "/utility unit category amount from_unit to_unit", True), ("Others", "/utility percent · time · bmi · random", True)]}, discord_module)

    @utility_help.command(name="calc", description="Kira formula matematik dengan selamat")
    @bridge.bridge_option("expression", str, description="Contoh: (250 + 150) * 3 atau sqrt(81)", max_length=MAX_EXPRESSION_LENGTH)
    async def utility_calc(ctx: Any, expression: str) -> None:
        try: await _respond_utility(ctx, await run_utility("calc", {"expression": expression}), discord_module)
        except ValueError as error: await ctx.respond(f"❌ {error}", ephemeral=bool(getattr(ctx, "is_app", False)))

    @utility_help.command(name="currency", description="Tukar mata wang menggunakan kadar rujukan")
    @bridge.bridge_option("amount", float, description="Jumlah mata wang", min_value=0.000001, max_value=1_000_000_000_000)
    @bridge.bridge_option("base", str, description="Kod asal, contoh USD", min_length=3, max_length=3)
    @bridge.bridge_option("quote", str, description="Kod sasaran, contoh MYR", min_length=3, max_length=3)
    async def utility_currency(ctx: Any, amount: float, base: str, quote: str) -> None:
        try: await _respond_utility(ctx, await run_utility("currency", {"amount": amount, "base": base, "quote": quote}), discord_module)
        except (ValueError, InvalidOperation) as error: await ctx.respond(f"❌ {error}", ephemeral=bool(getattr(ctx, "is_app", False)))

    @utility_help.command(name="unit", description="Tukar unit panjang, berat, suhu atau kelajuan")
    @bridge.bridge_option("category", str, description="Kategori unit", choices=["length", "mass", "temperature", "speed"])
    @bridge.bridge_option("amount", float, description="Nilai asal")
    @bridge.bridge_option("from_unit", str, description="Unit asal, contoh km / kg / c", max_length=8)
    @bridge.bridge_option("to_unit", str, description="Unit sasaran, contoh mi / lb / f", max_length=8)
    async def utility_unit(ctx: Any, category: str, amount: float, from_unit: str, to_unit: str) -> None:
        try: await _respond_utility(ctx, await run_utility("unit", {"category": category, "amount": amount, "from_unit": from_unit, "to_unit": to_unit}), discord_module)
        except ValueError as error: await ctx.respond(f"❌ {error}", ephemeral=bool(getattr(ctx, "is_app", False)))

    @utility_help.command(name="percent", description="Kira nilai peratus, kenaikan atau pengurangan")
    @bridge.bridge_option("operation", str, description="Jenis pengiraan", choices=["of", "increase", "decrease"])
    @bridge.bridge_option("percentage", float, description="Nilai peratus", min_value=0, max_value=1_000_000)
    @bridge.bridge_option("amount", float, description="Jumlah asas")
    async def utility_percent(ctx: Any, operation: str, percentage: float, amount: float) -> None:
        try: await _respond_utility(ctx, await run_utility("percent", {"operation": operation, "percentage": percentage, "amount": amount}), discord_module)
        except ValueError as error: await ctx.respond(f"❌ {error}", ephemeral=bool(getattr(ctx, "is_app", False)))

    @utility_help.command(name="time", description="Tukar masa ISO 8601 ke zon masa pilihan")
    @bridge.bridge_option("timezone", str, description="Zon IANA, contoh Asia/Kuala_Lumpur", max_length=64)
    @bridge.bridge_option("datetime", str, description="ISO 8601 + UTC offset; kosong = waktu sekarang", required=False, max_length=64)
    async def utility_time(ctx: Any, timezone: str, datetime: str | None = None) -> None:
        try: await _respond_utility(ctx, await run_utility("time", {"timezone": timezone, "datetime": datetime}), discord_module)
        except ValueError as error: await ctx.respond(f"❌ {error}", ephemeral=bool(getattr(ctx, "is_app", False)))

    @utility_help.command(name="bmi", description="Kira BMI dewasa sebagai rujukan umum")
    @bridge.bridge_option("weight_kg", float, description="Berat dalam kg", min_value=0.1, max_value=500)
    @bridge.bridge_option("height_cm", float, description="Tinggi dalam cm", min_value=30, max_value=300)
    async def utility_bmi(ctx: Any, weight_kg: float, height_cm: float) -> None:
        try: await _respond_utility(ctx, await run_utility("bmi", {"weight_kg": weight_kg, "height_cm": height_cm}), discord_module)
        except ValueError as error: await ctx.respond(f"❌ {error}", ephemeral=bool(getattr(ctx, "is_app", False)))

    @utility_help.command(name="random", description="Jana nombor rawak, dadu atau coin toss")
    @bridge.bridge_option("mode", str, description="Jenis rawak", choices=["number", "dice", "coin"])
    @bridge.bridge_option("minimum", int, description="Minimum untuk mode number (default 1)", required=False, min_value=-1_000_000, max_value=1_000_000)
    @bridge.bridge_option("maximum", int, description="Maximum untuk mode number (default 100)", required=False, min_value=-1_000_000, max_value=1_000_000)
    async def utility_random(ctx: Any, mode: str, minimum: int | None = None, maximum: int | None = None) -> None:
        try: await _respond_utility(ctx, await run_utility("random", {"mode": mode, "minimum": minimum, "maximum": maximum}), discord_module)
        except ValueError as error: await ctx.respond(f"❌ {error}", ephemeral=bool(getattr(ctx, "is_app", False)))
