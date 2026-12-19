# Discord adapter and voice dependency decision

## Selected library

Use **Pycord 2.8.1** for the Python Discord runtime. It supports Python 3.10–3.14 and provides the application API, slash commands, prefixed commands and a bridge extension for commands shared between both styles. This project's runtime floor is Python 3.11.

Keep `py-cord` as an optional dependency so pure storage/core consumers do not need a Discord client. Install the base Discord layer with:

```powershell
python -m pip install -e ".[discord]"
```

Install voice support separately:

```powershell
python -m pip install -e ".[voice]"
```

## Voice dependency pin

The voice extra uses `py-cord[voice]==2.8.1` and explicitly pins `davey==0.1.5`. Pycord 2.8.1's upstream voice requirement accepts davey 0.2.0, but the 0.2.0 transition API is incompatible with the current 2.8.1 handshake path and causes unencrypted outgoing frames. The upstream issue reports that davey 0.1.5 works and was closed after pinning down davey. Do not remove the pin until a newer Pycord release is verified against a real Discord voice channel.

Pycord 2.8.1's voice extra requires PyNaCl in the 1.6.x range. FFmpeg remains an external executable and will be checked by the future voice runtime's startup validation.

## Integration boundary

- Use one Discord implementation only; do not install `discord.py` beside `py-cord` because both expose the `discord` import package.
- Gateway login, intents, command loading, shutdown and structured logging belong in `runtime/` adapters.
- Music queue and player orchestration remain separate services; the client library must not own persistent music state.
- Keep voice optional so tests for core, storage and metadata work without FFmpeg, PyNaCl or davey.

## Upstream references

- https://docs.pycord.dev/en/v2.8.1/installing.html
- https://docs.pycord.dev/en/v2.8.1/ext/commands/api.html
- https://docs.pycord.dev/en/v2.8.1/ext/bridge/index.html
- https://github.com/Pycord-Development/pycord/issues/3442
