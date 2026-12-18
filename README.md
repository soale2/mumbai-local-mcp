<img width="100%" src="assets/header.png" alt="Comic poster with the title Mumbai Local, for your AI. A purple and maroon local train passes old and new Mumbai buildings. The text says: An MCP server that answers questions about Mumbai local trains. A speech bubble asks: Next fast train from Thane to CSMT after 6 pm? Your AI replies: Here are the next 3 fast trains from Thane after 6:00 pm. A note says: VT, CST or CSMT: all names work.">

<img width="100%" src="assets/tools.png" alt="Comic poster that shows four tools for all lines: Central, Western, Harbour and Trans-Harbour. find_station finds a station from its name. next_trains gives the next direct trains between two stations after a time. route plans a trip with changes. line_info lists the stations on a line in order, with interchanges. Below, a diagram shows how it works. The AI assistant asks the MCP server. The MCP server uses timetable data in SQLite, built from the official Central and Western Railway timetable PDFs.">

# Mumbai Local MCP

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

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer.

> **Heads up:** this project is still in development. The repo has no converted timetable yet. The server has no train data until you build it (see "Build the data").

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

**3. Add it to Claude Desktop**

Open the Claude Desktop config file (`claude_desktop_config.json`). Add this text. Change the two paths to the folder of your clone. `MUMBAI_LOCAL_DB` is the path of the database that you build (see "Build the data").

```json
{
  "mcpServers": {
    "mumbai-local": {
      "command": "uv",
      "args": ["--directory", "C:/path/to/mumbai-local-mcp", "run", "mumbai-local-mcp"],
      "env": {"MUMBAI_LOCAL_DB": "C:/path/to/mumbai-local-mcp/pipeline/out/timetable.sqlite"}
    }
  }
}
```

Restart Claude Desktop. Then ask it about a train.

## Build the data

Download the timetable PDFs from the Central Railway and Western Railway websites. Save them in `pipeline/pdfs/` with these file names:

| File name | Content |
|---|---|
| `cr-main-dn.pdf` | Central main line, Down trains |
| `cr-main-up.pdf` | Central main line, Up trains |
| `cr-harbour-dn.pdf` | Harbour line, Down trains |
| `cr-harbour-up.pdf` | Harbour line, Up trains |
| `cr-transharbour.pdf` | Trans-Harbour line, both directions |
| `wr-dn.pdf` | Western line, Down trains |
| `wr-up.pdf` | Western line, Up trains |

Convert the PDFs to one JSON file.

```bash
uv run --group pipeline python -m pipeline.import_timetables --pdf-dir pipeline/pdfs --out pipeline/out/timetable.json
```

Give `--cr-effective` or `--wr-effective` (format `YYYY-MM-DD`) only when your PDF is newer than the date in the converter.

Build the SQLite database from the JSON file. For `--effective`, give the start date of the newest PDF.

```bash
uv run python -m pipeline.build_db --json pipeline/out/timetable.json --out pipeline/out/timetable.sqlite --effective YYYY-MM-DD
```

Check the database.

```bash
uv run python -m pipeline.validate pipeline/out/timetable.sqlite
```

The command prints `no problems found` when the data is good. A line that starts with `warning` is not a problem.

Restart Claude Desktop to use the new database. If you start the server from a terminal, first set the environment variable `MUMBAI_LOCAL_DB` to the path of the SQLite file.

## Example questions

- "Next fast train from Thane to CSMT after 6 pm?"
- "When is the next slow train from Dombivli to Kurla?"
- "I am at VT. What trains go to Kalyan after 9:30 pm?"
- "How do I go from Thane to Bandra? Show me the trains for each part."
- "List the stations on the harbour line in order."
- "Which stations are interchanges on WR?"
- "Which station do people mean when they say CST?"

## Data source and limits

All train times come from the official suburban timetable PDFs of **Central Railway** and **Western Railway**. A small pipeline converts the PDFs to a SQLite database. The server reads that database. Thank you to both railways for publishing the timetables.

Keep these limits in mind:

- **Times are scheduled, not live.** The server does not know about delays, cancellations or mega blocks. Check the station boards or official notices before you travel.
- **No platform numbers.**
- **The timetable changes from time to time.** The data is only as new as the last PDFs that you converted.

The PDF converter is adapted from [rail-view](https://github.com/56steve/rail-view) (MIT license). Thank you for sharing it.

## Roadmap

- Mega block and disruption information
- A hosted server that you add by URL
- A PyPI package, so you can run `uvx mumbai-local-mcp`
- Platform numbers

## License

MIT. See [LICENSE](LICENSE).
