# Kirin-Bots Utility Module

Utility commands are implemented in both the Windows Node.js and Windows Python runtimes. The calculation engine uses an allowlisted parser/evaluator; it does not execute arbitrary JavaScript or Python expressions.

## Calculator

Use /utility calc expression (Node.js prefix aliases also accept ~calc expression).

Examples:

    (250 + 150) * 3
    sin(pi / 2)
    log(100)
    ln(e)
    factorial(5)
    min(2, 8, 3)
    max(2, 8, 3)
    pow(2, 10)

Supported operators: +, -, *, /, %, ^ and **; parentheses and scientific notation are accepted. Power is right-associative.

Constants: pi, e, tau.

Functions: sqrt, abs, sin, cos, tan, asin, acos, atan, sinh, cosh, tanh, ln, log, log10, exp, floor, ceil, round, factorial, min, max, pow, hypot, deg and rad. Trigonometric functions use radians. Use deg(x) to convert radians to degrees and rad(x) to convert degrees to radians. log(x) means base 10; log(x, base) uses the supplied base. Factorial accepts integer values from 0 to 69.

The parser limits expression length and token/AST count, validates function arity and rejects non-finite, out-of-domain or excessively large results.

## Currency

/utility currency amount base quote

Use three-letter ISO 4217 currency codes, for example 100 USD MYR. The result displays the reference-rate date and Frankfurter as the data source. Rates are reference data, not live trading quotes; successful pairs are cached for 15 minutes.

Node.js prefix alias: ~currency 100 USD MYR.

## Unit converter

/utility unit category amount from_unit to_unit

| Category | Available units |
|---|---|
| length | mm, cm, m, km, um, in, ft, yd, mi, nmi |
| mass | mg, g, kg, t, oz, lb, st |
| speed | m/s, km/h, mph, knot, ft/s |
| temperature | c, f, k |
| volume | ml, l, m3, tsp, tbsp, cup, pt, qt, gal |
| area | mm2, cm2, m2, km2, ha, acre, ft2 |
| data | B, KB, MB, GB, TB, KiB, MiB, GiB, TiB |

Data units distinguish decimal prefixes (KB/MB/GB/TB) from binary prefixes (KiB/MiB/GiB/TiB). Data unit symbols are case-sensitive. Other unit symbols are case-insensitive. Temperature conversion rejects values below absolute zero.

Node.js prefix alias: ~unit length 2 km m.

## Percentage

/utility percent operation percentage amount

- of: calculate a percentage of an amount.
- reverse: calculate the base amount when the supplied amount represents the given percentage.
- increase: apply a percentage increase.
- decrease: apply a percentage decrease.

Node.js prefix alias: ~percent increase 10 200.

## Time zone

/utility time timezone [datetime]

Use an IANA zone such as Asia/Kuala_Lumpur. An optional datetime must be ISO 8601 with an explicit UTC offset, for example 2026-12-25T18:30:00+08:00. When omitted, the current time is converted.

Node.js prefix alias: ~time Asia/Kuala_Lumpur.

## BMI

/utility bmi weight_kg height_cm

Displays BMI, its adult reference category and the corresponding adult healthy-weight reference interval for the supplied height. This is a general reference, not a medical assessment.

Node.js prefix alias: ~bmi 70 175.

## Random generator

/utility random mode

- number: random integer from 1 to 100 by default; optional minimum/maximum values allow -1,000,000 to 1,000,000.
- dice: defaults to one six-sided die; configure sides from 2 to 1,000 and count from 1 to 20.
- coin: one toss by default; configure count from 1 to 20.

Node.js prefix examples: ~random number 10 50, ~random dice 20 3, ~random coin 5.

## Runtime parity

Node.js exposes /utility plus the short prefix aliases above. Python exposes the corresponding /utility bridge group and ~utility prefix group. The calculator, conversion tables, percentage rules, BMI limits and random bounds are kept aligned. Music Player and Radio commands are separate and are not changed by this module.
