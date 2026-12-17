<img width="100%" src="assets/header.png" alt="A dotted FigJam style board. A dark pill at the top says &quot;MCP server · Mumbai&quot;. Below it, a big bold title says &quot;Mumbai Local, for your AI&quot;, with the word AI on a yellow highlight. A line of text says &quot;An MCP server that lets AI assistants answer questions about Mumbai local trains.&quot; A tilted yellow sticky note with the tag &quot;Try asking&quot; shows the question &quot;Next fast train from Thane to CSMT after 6 pm?&quot; and the answer &quot;Your AI: Here are the next 3 fast trains from Thane after 18:00. Times come from the official timetable.&quot; A purple handwritten note with an arrow points at the sticky and says &quot;VT, CST or CSMT? all of them work!&quot;">

<img width="100%" src="assets/tools.png" alt="A dotted FigJam style board with two frames. The blue frame &quot;Tools&quot; holds four sticky notes. Yellow sticky, tag &quot;Central line&quot;, tool next_trains: the next direct trains from one station to another, after a time you pick. Green sticky, tag &quot;Central line&quot;, tool find_station: matches a station name, even old ones like VT or CST. Purple sticky, tag &quot;Soon&quot;, tool route: plans a trip with a change of train, like Thane to Bandra via Dadar. Red sticky, tag &quot;Soon&quot;, tool line_info: lists the stations on a line in order, with interchanges marked. A handwritten note with an arrow up says &quot;two more on the way&quot;. The green frame &quot;How it works&quot; shows a flow of three sticky notes joined by arrows: AI assistant (Claude Desktop or another MCP client asks a question), then MCP server (mumbai-local-mcp runs on your computer and picks the trains), then Timetable data (SQLite), built from the official Central Railway timetable PDFs.">

# Mumbai Local MCP

Ask your AI assistant about Mumbai local trains and get a straight answer. This small MCP server reads the official Central Railway timetable and finds the next train for you. For now it covers the Central main line, from CSMT to Kasara and Khopoli. Times come from the timetable, so delays do not show up.

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer.

> **Heads up:** this is still being built. The converted timetable is not in the repo yet, so the server has no train data to read until it lands.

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

The server talks over stdio, so it waits quietly for an MCP client. That is normal.

**3. Add it to Claude Desktop**

Open your Claude Desktop config file (`claude_desktop_config.json`) and add this. Change the path to the folder where you cloned the repo.

```json
{
  "mcpServers": {
    "mumbai-local": {
      "command": "uv",
      "args": ["--directory", "C:/path/to/mumbai-local-mcp", "run", "mumbai-local-mcp"]
    }
  }
}
```

Restart Claude Desktop. Now ask it about a train!

## Example questions

- "Next fast train from Thane to CSMT after 6 pm?"
- "When is the next slow train from Dombivli to Kurla?"
- "I am at VT. What trains go to Kalyan after 9:30 pm?"
- "Which station do people mean when they say CST?"

## Data source and limits

All train times come from the official **Central Railway** suburban timetable PDFs. A small pipeline turns the PDFs into a SQLite database, and the server reads that database. Big thanks to Central Railway for publishing the timetable.

Please keep these limits in mind:

- **Times are scheduled, not live.** The server does not know about delays, cancellations or mega blocks. Check the station boards or official notices before you run for a train.
- **Only the Central main line for now.** That is CSMT to Kasara and CSMT to Khopoli. Western, Harbour and Trans-Harbour lines are on the roadmap.
- **No platform numbers yet.**
- **The timetable changes now and then.** The data is only as fresh as the last PDF we converted.

The PDF converter is adapted from [rail-view](https://github.com/56steve/rail-view) (MIT license). Thank you for sharing it!

## Roadmap

- `route` tool: trips with a change of train
- `line_info` tool: the stations on each line, in order
- Western, Harbour and Trans-Harbour lines
- Mega block and disruption info
- A hosted server that you add by URL
- A PyPI package, so you can run `uvx mumbai-local-mcp`
- Platform numbers

## License

MIT. See [LICENSE](LICENSE).
