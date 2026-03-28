import os, json, re
import asyncpg
import google.generativeai as genai
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional, List
import httpx

app = FastAPI(title="MCPHub API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

DATABASE_URL = os.getenv("DATABASE_URL", "")
GEMINI_KEY = os.getenv("GEMINI_API_KEY", "")
OPENROUTER_KEY = os.getenv("OPENROUTER_API_KEY", "")

def get_db_url():
    return DATABASE_URL.split("?")[0]

async def get_conn():
    return await asyncpg.connect(get_db_url(), ssl="require")

async def call_ai(prompt: str) -> str:
    try:
        genai.configure(api_key=GEMINI_KEY)
        model = genai.GenerativeModel("gemini-2.0-flash")
        resp = model.generate_content(prompt)
        return resp.text
    except Exception:
        pass
    try:
        async with httpx.AsyncClient() as client:
            r = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {OPENROUTER_KEY}"},
                json={"model": "anthropic/claude-3-haiku", "messages": [{"role": "user", "content": prompt}]},
                timeout=30
            )
            return r.json()["choices"][0]["message"]["content"]
    except Exception:
        pass
    return "AI description unavailable"

CATEGORIES = ["Developer Tools", "Data & Analytics", "Productivity", "Finance", "Communication", "Security", "AI & ML", "Other"]

@app.on_event("startup")
async def startup():
    conn = await get_conn()
    await conn.execute("""
        CREATE SCHEMA IF NOT EXISTS mcphub;
        CREATE TABLE IF NOT EXISTS mcphub.servers (
            id SERIAL PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            description TEXT,
            github_url VARCHAR(1000),
            npm_package VARCHAR(255),
            category VARCHAR(100) DEFAULT 'Other',
            tags TEXT[] DEFAULT '{}',
            tools_count INTEGER DEFAULT 0,
            stars INTEGER DEFAULT 0,
            verified BOOLEAN DEFAULT false,
            featured BOOLEAN DEFAULT false,
            install_command TEXT,
            config_example TEXT,
            created_at TIMESTAMPTZ DEFAULT NOW()
        );
        CREATE TABLE IF NOT EXISTS mcphub.test_runs (
            id SERIAL PRIMARY KEY,
            server_id INTEGER REFERENCES mcphub.servers(id) ON DELETE SET NULL,
            config_json TEXT NOT NULL,
            result TEXT,
            status VARCHAR(20) DEFAULT 'completed',
            created_at TIMESTAMPTZ DEFAULT NOW()
        );
    """)

    count = await conn.fetchval("SELECT COUNT(*) FROM mcphub.servers")
    if count == 0:
        servers = [
            ("filesystem", "Access and manipulate local filesystem — read, write, list directories, search files. Essential for any file-based workflow.", "https://github.com/modelcontextprotocol/servers", "@modelcontextprotocol/server-filesystem", "Developer Tools", ["files", "io", "local"], 8, 4200, True, True,
             "npx -y @modelcontextprotocol/server-filesystem /path/to/dir",
             '{"mcpServers":{"filesystem":{"command":"npx","args":["-y","@modelcontextprotocol/server-filesystem","/Users/you/Desktop"]}}}'),
            ("github", "Interact with GitHub — read repos, issues, PRs, create commits, manage branches. Full GitHub API via MCP.", "https://github.com/modelcontextprotocol/servers", "@modelcontextprotocol/server-github", "Developer Tools", ["github", "git", "vcs"], 15, 3800, True, True,
             "GITHUB_PERSONAL_ACCESS_TOKEN=<token> npx -y @modelcontextprotocol/server-github",
             '{"mcpServers":{"github":{"command":"npx","args":["-y","@modelcontextprotocol/server-github"],"env":{"GITHUB_PERSONAL_ACCESS_TOKEN":"your-token"}}}}'),
            ("postgres", "Connect directly to PostgreSQL databases — run queries, inspect schemas, manage data. Full read/write access.", "https://github.com/modelcontextprotocol/servers", "@modelcontextprotocol/server-postgres", "Data & Analytics", ["database", "sql", "postgres"], 6, 2900, True, True,
             "npx -y @modelcontextprotocol/server-postgres postgresql://user:pass@host/db",
             '{"mcpServers":{"postgres":{"command":"npx","args":["-y","@modelcontextprotocol/server-postgres","postgresql://localhost/mydb"]}}}'),
            ("brave-search", "Web search via Brave Search API. Get real-time search results, news, and web content.", "https://github.com/modelcontextprotocol/servers", "@modelcontextprotocol/server-brave-search", "Developer Tools", ["search", "web", "research"], 3, 2100, True, False,
             "BRAVE_API_KEY=<key> npx -y @modelcontextprotocol/server-brave-search",
             '{"mcpServers":{"brave-search":{"command":"npx","args":["-y","@modelcontextprotocol/server-brave-search"],"env":{"BRAVE_API_KEY":"your-key"}}}}'),
            ("slack", "Send messages, read channels, manage Slack workspaces. Full Slack API integration.", "https://github.com/modelcontextprotocol/servers", "@modelcontextprotocol/server-slack", "Communication", ["slack", "messaging", "team"], 12, 1800, True, False,
             "SLACK_BOT_TOKEN=<token> npx -y @modelcontextprotocol/server-slack",
             '{"mcpServers":{"slack":{"command":"npx","args":["-y","@modelcontextprotocol/server-slack"],"env":{"SLACK_BOT_TOKEN":"xoxb-your-token"}}}}'),
            ("puppeteer", "Browser automation via Puppeteer — screenshot pages, fill forms, scrape dynamic content, run JS.", "https://github.com/modelcontextprotocol/servers", "@modelcontextprotocol/server-puppeteer", "Developer Tools", ["browser", "automation", "scraping"], 7, 1600, True, False,
             "npx -y @modelcontextprotocol/server-puppeteer",
             '{"mcpServers":{"puppeteer":{"command":"npx","args":["-y","@modelcontextprotocol/server-puppeteer"]}}}'),
            ("google-maps", "Access Google Maps — geocoding, directions, place search, distance matrix.", None, "@modelcontextprotocol/server-google-maps", "Productivity", ["maps", "location", "geo"], 5, 1200, True, False,
             "GOOGLE_MAPS_API_KEY=<key> npx -y @modelcontextprotocol/server-google-maps",
             '{"mcpServers":{"google-maps":{"command":"npx","args":["-y","@modelcontextprotocol/server-google-maps"],"env":{"GOOGLE_MAPS_API_KEY":"your-key"}}}}'),
            ("linear", "Manage Linear issues, projects, teams. Create, update, and query your Linear workspace.", "https://github.com/linearity-ai/linear-mcp", None, "Productivity", ["linear", "project-management", "issues"], 10, 980, False, False,
             "LINEAR_API_KEY=<key> npx -y linear-mcp",
             '{"mcpServers":{"linear":{"command":"npx","args":["-y","linear-mcp"],"env":{"LINEAR_API_KEY":"your-key"}}}}'),
            ("stripe", "Access Stripe API — customers, payments, subscriptions, invoices. Build financial workflows with AI.", None, "mcp-stripe", "Finance", ["stripe", "payments", "billing"], 18, 870, False, True,
             "STRIPE_API_KEY=<key> npx -y mcp-stripe",
             '{"mcpServers":{"stripe":{"command":"npx","args":["-y","mcp-stripe"],"env":{"STRIPE_API_KEY":"sk_test_your-key"}}}}'),
            ("notion", "Read and write Notion pages, databases, blocks. Full Notion API access for knowledge management.", None, "@notionhq/notion-mcp-server", "Productivity", ["notion", "notes", "knowledge-base"], 9, 1450, True, False,
             "NOTION_API_KEY=<key> npx -y @notionhq/notion-mcp-server",
             '{"mcpServers":{"notion":{"command":"npx","args":["-y","@notionhq/notion-mcp-server"],"env":{"NOTION_API_KEY":"secret_your-key"}}}}'),
        ]
        for s in servers:
            await conn.execute("""
                INSERT INTO mcphub.servers (name,description,github_url,npm_package,category,tags,tools_count,stars,verified,featured,install_command,config_example)
                VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12)
            """, *s)
    await conn.close()

class ServerSubmit(BaseModel):
    name: str
    github_url: Optional[str] = None
    npm_package: Optional[str] = None
    category: Optional[str] = "Other"
    tags: Optional[List[str]] = []
    install_command: Optional[str] = None
    config_example: Optional[str] = None

class TestRequest(BaseModel):
    config_json: str
    server_id: Optional[int] = None

@app.get("/health")
async def health():
    return {"status": "ok", "service": "mcphub-api"}

@app.get("/api/stats")
async def stats():
    conn = await get_conn()
    total = await conn.fetchval("SELECT COUNT(*) FROM mcphub.servers")
    verified = await conn.fetchval("SELECT COUNT(*) FROM mcphub.servers WHERE verified=true")
    featured = await conn.fetchval("SELECT COUNT(*) FROM mcphub.servers WHERE featured=true")
    by_cat = await conn.fetch("SELECT category, COUNT(*) as count FROM mcphub.servers GROUP BY category ORDER BY count DESC")
    await conn.close()
    return {"total_servers": total, "verified_servers": verified, "featured_servers": featured, "by_category": [dict(r) for r in by_cat]}

@app.get("/api/servers")
async def list_servers(category: Optional[str] = None, search: Optional[str] = None, featured: Optional[bool] = None):
    conn = await get_conn()
    q = "SELECT * FROM mcphub.servers WHERE 1=1"
    params = []
    i = 1
    if category:
        q += f" AND category=${i}"; params.append(category); i+=1
    if search:
        q += f" AND (name ILIKE ${i} OR description ILIKE ${i})"; params.append(f"%{search}%"); i+=1
    if featured is not None:
        q += f" AND featured=${i}"; params.append(featured); i+=1
    q += " ORDER BY featured DESC, stars DESC"
    rows = await conn.fetch(q, *params)
    await conn.close()
    return [dict(r) for r in rows]

@app.get("/api/servers/{server_id}")
async def get_server(server_id: int):
    conn = await get_conn()
    row = await conn.fetchrow("SELECT * FROM mcphub.servers WHERE id=$1", server_id)
    await conn.close()
    if not row: raise HTTPException(404, "Server not found")
    return dict(row)

@app.post("/api/servers")
async def submit_server(req: ServerSubmit):
    prompt = f"""Describe this MCP (Model Context Protocol) server in 1-2 sentences for developers.
Name: {req.name}
GitHub: {req.github_url or 'N/A'}
NPM: {req.npm_package or 'N/A'}
Category: {req.category}
Tags: {', '.join(req.tags or [])}
Write a clear, technical description of what this MCP server does and why developers would use it."""
    description = await call_ai(prompt)
    if not description: description = f"{req.name} MCP server for {req.category}."
    description = description.strip()[:500]

    conn = await get_conn()
    row = await conn.fetchrow("""
        INSERT INTO mcphub.servers (name,description,github_url,npm_package,category,tags,install_command,config_example)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8) RETURNING *
    """, req.name, description, req.github_url, req.npm_package, req.category,
        req.tags or [], req.install_command, req.config_example)
    await conn.close()
    return dict(row)

@app.post("/api/test")
async def test_config(req: TestRequest):
    prompt = f"""Analyze this MCP server configuration and explain what it does.

Config:
{req.config_json}

Return a JSON object:
{{
  "server_name": "name of the MCP server",
  "tools": ["list", "of", "inferred", "tools"],
  "capabilities": "what this server can do in 2 sentences",
  "use_cases": ["3 practical use cases"],
  "valid": true/false,
  "issues": "any config issues found or null"
}}

Return ONLY valid JSON."""

    raw = await call_ai(prompt)
    result = {}
    if raw:
        try:
            clean = raw.strip()
            if clean.startswith("```"): clean = re.sub(r"```[a-z]*\n?", "", clean).strip("` \n")
            result = json.loads(clean)
        except:
            result = {"capabilities": raw[:500], "valid": True, "tools": [], "use_cases": []}

    conn = await get_conn()
    await conn.execute(
        "INSERT INTO mcphub.test_runs (server_id, config_json, result, status) VALUES ($1,$2,$3,$4)",
        req.server_id, req.config_json, json.dumps(result), "completed"
    )
    await conn.close()
    return result
