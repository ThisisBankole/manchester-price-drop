export interface Env {
  DB: D1Database;
}

interface PriceDrop {
  id: number;
  address_key: string;
  current_transaction_id: string;
  previous_transaction_id: string;
  paon: string;
  saon: string;
  street: string;
  postcode: string;
  town: string;
  property_type: string;
  previous_price: number;
  previous_date: string;
  current_price: number;
  sold_date: string;
  drop_amount: number;
  drop_percent: number;
  detected_at: string;
}

interface SyncLog {
  id: number;
  ran_at: string;
  transactions_added: number;
  transactions_updated: number;
  transactions_deleted: number;
  drops_found: number;
  status: string;
  error_message: string | null;
}

interface FormattedDrop {
  id: number;
  address: string;
  paon: string;
  saon: string;
  street: string;
  postcode: string;
  town: string;
  property_type: string;
  previous_price: number;
  previous_date: string;
  current_price: number;
  sold_date: string;
  drop_amount: number;
  drop_percent: number;
}

const CORS_HEADERS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

function jsonResponse(data: unknown, status: number = 200): Response {
  return new Response(JSON.stringify(data), {
    status,
    headers: { ...CORS_HEADERS, "Content-Type": "application/json" },
  });
}

function formatAddress(row: PriceDrop): string {
  const parts = [];
  if (row.saon) parts.push(row.saon);
  if (row.paon) parts.push(row.paon);
  if (row.street) parts.push(titleCase(row.street));
  if (row.town) parts.push(titleCase(row.town));
  if (row.postcode) parts.push(row.postcode);
  return parts.join(", ");
}

function titleCase(str: string): string {
  return str.replace(/\b\w/g, (c) => c.toUpperCase());
}

function formatDrop(row: PriceDrop): FormattedDrop {
  return {
    id: row.id,
    address: formatAddress(row),
    paon: row.paon,
    saon: row.saon,
    street: row.street,
    postcode: row.postcode,
    town: row.town,
    property_type: row.property_type,
    previous_price: row.previous_price,
    previous_date: row.previous_date,
    current_price: row.current_price,
    sold_date: row.sold_date,
    drop_amount: row.drop_amount,
    drop_percent: Math.round(row.drop_percent * 10) / 10,
  };
}

export default {
  async fetch(request: Request, env: Env): Promise<Response> {
    const url = new URL(request.url);
    const path = url.pathname.replace(/\/$/, "");
    const params = url.searchParams;

    // Handle CORS preflight
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: CORS_HEADERS });
    }

    // Route: /health
    if (path === "/health") {
      return health(env);
    }

    // Route: /towns
    if (path === "/towns") {
      return towns(env);
    }

    // Route: /drops/:id
    const dropsMatch = path.match(/^\/drops\/(\d+)$/);
    if (dropsMatch) {
      return dropById(env, parseInt(dropsMatch[1], 10));
    }

    // Route: /drops
    if (path === "/drops" || path === "") {
      return drops(env, params);
    }

    return jsonResponse({ error: "Not found" }, 404);
  },
};

async function health(env: Env): Promise<Response> {
  try {
    const result = await env.DB.prepare(
      "SELECT id, ran_at, status, drops_found, transactions_added FROM sync_log ORDER BY id DESC LIMIT 1"
    ).first<SyncLog>();

    const lastSync = result
      ? {
          id: result.id,
          ran_at: result.ran_at,
          status: result.status,
          drops_found: result.drops_found,
          transactions_added: result.transactions_added,
        }
      : null;

    return jsonResponse({ status: "ok", last_sync: lastSync });
  } catch (e) {
    return jsonResponse({ status: "error", error: String(e) }, 500);
  }
}

async function towns(env: Env): Promise<Response> {
  try {
    const result = await env.DB.prepare(
      "SELECT town, COUNT(*) as count FROM price_drops GROUP BY town ORDER BY count DESC"
    ).all<{ town: string; count: number }>();

    const townsList = result.results.map((r) => ({ name: r.town, count: r.count }));
    return jsonResponse({ towns: townsList });
  } catch (e) {
    return jsonResponse({ error: String(e) }, 500);
  }
}

async function drops(env: Env, params: URLSearchParams): Promise<Response> {
  try {
    const town = params.get("town");
    const postcode = params.get("postcode");
    const propType = params.get("type");
    const minPct = params.get("min_pct");
    const limit = Math.min(parseInt(params.get("limit") || "50", 10), 200);
    const offset = Math.max(parseInt(params.get("offset") || "0", 10), 0);

    const conditions: string[] = [];

    if (town) {
      conditions.push(`town = '${town.trim().toUpperCase()}'`);
    }
    if (postcode) {
      conditions.push(`postcode LIKE '${postcode.trim().toUpperCase()}%'`);
    }
    if (propType) {
      conditions.push(`property_type = '${propType.trim().toLowerCase()}'`);
    }
    if (minPct) {
      conditions.push(`drop_percent >= ${parseFloat(minPct)}`);
    }

    // Build base queries based on conditions
    let countSql: string;
    let dataSql: string;

    if (conditions.length === 0) {
      // No filters - simple query
      countSql = "SELECT COUNT(*) as total FROM price_drops";
      dataSql = `SELECT id, address_key, paon, saon, street, postcode, town,
             property_type, previous_price, previous_date,
             current_price, sold_date, drop_amount, drop_percent
       FROM price_drops
       ORDER BY sold_date DESC
       LIMIT ${limit} OFFSET ${offset}`;
    } else {
      // With filters
      const whereClause = "WHERE " + conditions.join(" AND ");
      countSql = `SELECT COUNT(*) as total FROM price_drops ${whereClause}`;
      dataSql = `SELECT id, address_key, paon, saon, street, postcode, town,
             property_type, previous_price, previous_date,
             current_price, sold_date, drop_amount, drop_percent
       FROM price_drops ${whereClause}
       ORDER BY sold_date DESC
       LIMIT ${limit} OFFSET ${offset}`;
    }

    // Count query
    const countResult = await env.DB.prepare(countSql).first<{ total: number }>();
    const total = countResult?.total || 0;

    // Data query
    const dataResult = await env.DB.prepare(dataSql).all<PriceDrop>();

    const dropsList = dataResult.results.map(formatDrop);

    return jsonResponse({
      drops: dropsList,
      total,
      limit,
      offset,
    });
  } catch (e) {
    return jsonResponse({ error: String(e) }, 500);
  }
}

async function dropById(env: Env, dropId: number): Promise<Response> {
  try {
    const result = await env.DB.prepare(
      `SELECT id, address_key, paon, saon, street, postcode, town,
             property_type, previous_price, previous_date,
             current_price, sold_date, drop_amount, drop_percent
       FROM price_drops WHERE id = ?`
    ).bind(dropId).first<PriceDrop>();

    if (!result) {
      return jsonResponse({ error: "Not found" }, 404);
    }

    return jsonResponse({ drop: formatDrop(result) });
  } catch (e) {
    return jsonResponse({ error: String(e) }, 500);
  }
}
