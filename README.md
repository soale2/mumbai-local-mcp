<img width="100%" src="assets/header.png" alt="Comic poster with the title Mumbai Local, for your AI. A purple and maroon local train passes old and new Mumbai buildings. The text says: An MCP server that answers questions about Mumbai local trains. A speech bubble asks: Next fast train from Thane to CSMT after 6 pm? Your AI replies: Here are the next 3 fast trains from Thane after 6:00 pm. A note says: VT, CST or CSMT: all names work.">

<img width="100%" src="assets/tools.png" alt="Comic poster that shows four tools for all lines: Central, Western, Harbour and Trans-Harbour. find_station finds a station from its name. next_trains gives the next direct trains between two stations after a time. route plans a trip with changes. line_info lists the stations on a line in order, with interchanges. Below, a diagram shows how it works. The AI assistant asks the MCP server. The MCP server uses timetable data in SQLite, built from the official Central and Western Railway timetable PDFs.">

# Mumbai Local MCP

[![Test coverage](https://codecov.io/gh/soale2/mumbai-local-mcp/branch/main/graph/badge.svg)](https://codecov.io/gh/soale2/mumbai-local-mcp)

Ask your AI assistant about Mumbai local trains and get a clear answer. This small MCP server reads the official timetables of Central Railway and Western Railway. It finds the next train, plans a trip with changes, and lists the stations on a line. Times come from the timetable, so delays do not show.

## Lines covered

- **Central:** CSMT to Kasara, and CSMT to Khopoli.
- **Harbour:** CSMT to Panvel, and CSMT to Goregaon.
- **Trans-Harbour:** Thane to Vashi, and Thane to Panvel.
- **Western:** Churchgate to Virar.

## Tools

- `find_station` matches a station name. Old names like VT and CST work.
- `next_trains` gives the next direct trains from one station to another, after a time you pick.
- `route` plans a trip with changes. For example, Thane to Bandra with a change at Dadar. Then ask `next_trains` for each part of the trip.
- `line_info` lists the stations on a line in order, by branch. It marks the interchanges. Loose names like "WR" or "harbour line" work.
- `mega_blocks` lists the mega blocks on a date, with a link to each official notice.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer.

> **Heads up:** this project is still in development. The repo includes the train data, so you do not build it.

**1. Install**

```bash
git clone https://github.com/soale2/mumbai-local-mcp.git
cd mumbai-local-mcp
uv sync
```

**2. Run**

```bash
uv run mumbai-local-mcp
```

The server talks over stdio. It waits for an MCP client. This is normal.

**3. Connect your AI tool**

This is a standard MCP server. It works with any AI tool that can start a local MCP server (stdio). Claude, Cursor, VS Code, Gemini CLI and Codex are examples.

Most tools use this configuration. Change the path to the folder of your clone.

```json
{
  "mcpServers": {
    "mumbai-local": {
      "command": "uv",
      "args": ["--directory", "/path/to/mumbai-local-mcp", "run", "mumbai-local-mcp"]
    }
  }
}
```

Put it in the file that your tool reads:

| AI tool | Where to add the server |
|---|---|
| Claude Desktop | `claude_desktop_config.json`. Open it from Settings > Developer > Edit Config. |
| Cursor | `~/.cursor/mcp.json`, or `.cursor/mcp.json` in a project |
| Gemini CLI | `~/.gemini/settings.json` |
| VS Code | `.mcp.json` in the top folder of your project |
| Claude Code | Use the command below. |
| Codex | Use the command below. |
| Other tools | Find "MCP server" in the help of the tool. Give it the same command and arguments. |

For Claude Code:

```bash
claude mcp add mumbai-local -- uv --directory /path/to/mumbai-local-mcp run mumbai-local-mcp
```

For Codex:

```bash
codex mcp add mumbai-local -- uv --directory /path/to/mumbai-local-mcp run mumbai-local-mcp
```

If the file already has settings, keep them and add only the `mumbai-local` part. If the tool cannot find `uv`, give the full path of the `uv` program.

Restart your AI tool. Then ask it about a train.

Some tools can only connect to a server by URL. They cannot use this server yet. A hosted server is on the roadmap.

## Build the data

Do this only when you want to change the train data. The repo already includes a database.

Download the seven timetable PDFs. Save them in `pipeline/pdfs/` and keep the file names. The railways made these PDFs, but the original links on their websites do not work now. The links below go to the copies in the [rail-view](https://github.com/56steve/rail-view) project.

| PDF | Content | Start date |
|---|---|---|
| [`cr-main-dn.pdf`](https://raw.githubusercontent.com/56steve/rail-view/0629cb23e2efd22ca8972cad38112e9fda8b65ca/backend/data/timetables/cr-main-dn.pdf) | Central main line, Down trains | 5 October 2024 |
| [`cr-main-up.pdf`](https://raw.githubusercontent.com/56steve/rail-view/0629cb23e2efd22ca8972cad38112e9fda8b65ca/backend/data/timetables/cr-main-up.pdf) | Central main line, Up trains | 5 October 2024 |
| [`cr-harbour-dn.pdf`](https://raw.githubusercontent.com/56steve/rail-view/0629cb23e2efd22ca8972cad38112e9fda8b65ca/backend/data/timetables/cr-harbour-dn.pdf) | Harbour line, Down trains | 1 May 2026 |
| [`cr-harbour-up.pdf`](https://raw.githubusercontent.com/56steve/rail-view/0629cb23e2efd22ca8972cad38112e9fda8b65ca/backend/data/timetables/cr-harbour-up.pdf) | Harbour line, Up trains | 1 May 2026 |
| [`cr-transharbour.pdf`](https://raw.githubusercontent.com/56steve/rail-view/0629cb23e2efd22ca8972cad38112e9fda8b65ca/backend/data/timetables/cr-transharbour.pdf) | Trans-Harbour line, both directions | 13 January 2024 |
| [`wr-dn.pdf`](https://raw.githubusercontent.com/56steve/rail-view/0629cb23e2efd22ca8972cad38112e9fda8b65ca/backend/data/timetables/wr-dn.pdf) | Western line, Down trains | 1 September 2026 |
| [`wr-up.pdf`](https://raw.githubusercontent.com/56steve/rail-view/0629cb23e2efd22ca8972cad38112e9fda8b65ca/backend/data/timetables/wr-up.pdf) | Western line, Up trains | 1 September 2026 |

Convert the PDFs to one JSON file.

```bash
uv run --group pipeline python -m pipeline.import_timetables --pdf-dir pipeline/pdfs --out pipeline/out/timetable.json
```

Give `--cr-effective` or `--wr-effective` (format `YYYY-MM-DD`) only when your PDF is newer than the date in the converter.

Build the SQLite database from the JSON file. This command replaces the database in the repo. The start date of each line comes from the JSON file.

```bash
uv run python -m pipeline.build_db --json pipeline/out/timetable.json --out src/mumbai_local_mcp/data/snapshot.sqlite
```

Check the database.

```bash
uv run python -m pipeline.validate src/mumbai_local_mcp/data/snapshot.sqlite
```

The command prints `no problems found` when the data is good. A line that starts with `warning` is not a problem.

Restart your AI tool to use the new database. To use a database in a different folder, set the environment variable `MUMBAI_LOCAL_DB` to the path of the file.

## Add a mega block

The mega blocks are in [`mega_blocks.yaml`](src/mumbai_local_mcp/data/mega_blocks.yaml). The comments in the file show the format.

1. Read the official notices of Central Railway and Western Railway.
2. Add one entry for each block, with a link to the official notice.
3. If you read the notices of both railways, add the date to `checked_dates`.
4. Run `uv run pytest` and open a pull request.

## Example questions

- "Next fast train from Thane to CSMT after 6 pm?"
- "When is the next slow train from Dombivli to Kurla?"
- "I am at VT. What trains go to Kalyan after 9:30 pm?"
- "How do I go from Thane to Bandra? Show me the trains for each part."
- "List the stations on the harbour line in order."
- "Which stations are interchanges on WR?"
- "Is there a mega block on the harbour line this Sunday?"
- "Which station do people mean when they say CST?"

## Data source and limits

All train times come from the official suburban timetable PDFs of **Central Railway** and **Western Railway**. A small pipeline converts the PDFs to a SQLite database. The server reads that database. Thank you to both railways for publishing the timetables.

Keep these limits in mind:

- **Times are scheduled, not live.** The server does not know about delays. Check the station boards or official notices before you travel.
- **People add mega blocks by hand.** The list can be incomplete. Each answer tells you if a person checked the official notices for that date.
- **No platform numbers.**
- **Some data can be old.** The Central main line timetable is from October 2024 and the Trans-Harbour timetable is from January 2024. The railway can change trains after these dates. Each answer gives the timetable start date of its lines in `timetable_effective`.
- **Holidays use the Sunday timetable.** The holidays come from a Central Railway list. The server uses them for all lines. Some festival dates can change.

The PDF converter is adapted from [rail-view](https://github.com/56steve/rail-view) (MIT license). Thank you for sharing it.

## Roadmap

- A form to report a mega block
- A hosted server that you add by URL
- A PyPI package, so you can run `uvx mumbai-local-mcp`
- Platform numbers

## License

MIT. See [LICENSE](LICENSE).
