import { useEffect, useMemo, useRef, useState } from "react"
import { AgGridReact } from "ag-grid-react"
import { ModuleRegistry, AllCommunityModule } from "ag-grid-community"
import "ag-grid-community/styles/ag-grid.css"
import "ag-grid-community/styles/ag-theme-quartz.css"
import "./App.css"

ModuleRegistry.registerModules([AllCommunityModule])

const API = "https://manchester-api-worker.bjamgbadi.workers.dev"
const PAGE_SIZE = 50

const TOWNS = [
  "MANCHESTER", "BOLTON", "WIGAN", "OLDHAM", "ROCHDALE",
  "STOCKPORT", "SALFORD", "BURY", "TAMESIDE",
]

const TYPES = [
  { value: "", label: "All Types" },
  { value: "detached", label: "Detached" },
  { value: "semi-detached", label: "Semi-detached" },
  { value: "terraced", label: "Terraced" },
  { value: "flat-maisonette", label: "Flat" },
]

const DROP_TABS = [
  { key: "", label: "All Drops" },
  { key: "2", label: "2%+" },
  { key: "5", label: "5%+" },
  { key: "10", label: "10%+" },
  { key: "15", label: "15%+" },
]

function formatPrice(value) {
  if (value == null) return ""
  return "£" + value.toLocaleString("en-GB")
}

function formatDate(value) {
  if (!value) return ""
  return new Date(value).toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  })
}

function titleCase(value) {
  if (!value) return ""
  return value.toLowerCase().replace(/\b\w/g, (char) => char.toUpperCase())
}

function formatNumber(value) {
  if (value == null) return "0"
  return value.toLocaleString("en-GB")
}

function buildAddressParts(data) {
  return [data.saon, data.paon, data.street && titleCase(data.street)].filter(Boolean)
}

function getStatusTone(dropPercent) {
  if (dropPercent >= 15) return "strong"
  if (dropPercent >= 10) return "warm"
  return "calm"
}

function AddressCellRenderer({ data }) {
  const lineOne = buildAddressParts(data).join(", ")
  const lineTwo = [titleCase(data.town || ""), data.postcode].filter(Boolean).join(" • ")

  return (
    <div className="cell-address">
      <div className="cell-address__title">{lineOne || data.address}</div>
      <div className="cell-address__meta">{lineTwo || "Greater Manchester"}</div>
    </div>
  )
}

function PropertyTypeRenderer({ value }) {
  return <span className="cell-pill">{titleCase(value)}</span>
}

function SaleHistoryRenderer({ data }) {
  return (
    <div className="cell-stack">
      <strong>{formatPrice(data.current_price)}</strong>
      <span>{formatDate(data.sold_date)}</span>
    </div>
  )
}

function PreviousSaleRenderer({ data }) {
  return (
    <div className="cell-stack cell-stack--muted">
      <strong>{formatPrice(data.previous_price)}</strong>
      <span>{formatDate(data.previous_date)}</span>
    </div>
  )
}

function DropRenderer({ data }) {
  const tone = getStatusTone(data.drop_percent)

  return (
    <div className={`cell-drop cell-drop--${tone}`}>
      <strong>{formatPrice(data.drop_amount)}</strong>
      <span>{data.drop_percent.toFixed(1)}% below previous sale</span>
    </div>
  )
}

function StatCard({ label, value, hint }) {
  return (
    <div className="stat-card">
      <span className="stat-card__label">{label}</span>
      <strong className="stat-card__value">{value}</strong>
      <span className="stat-card__hint">{hint}</span>
    </div>
  )
}

function FilterTabs({ value, onChange }) {
  return (
    <div className="filter-tabs" role="tablist" aria-label="Minimum drop">
      {DROP_TABS.map((tab) => (
        <button
          key={tab.key || "all"}
          type="button"
          className={`filter-tabs__button ${value === tab.key ? "is-active" : ""}`}
          onClick={() => onChange(tab.key)}
        >
          {tab.label}
        </button>
      ))}
    </div>
  )
}

function DetailPanel({ data }) {
  if (!data) return null

  const yearsOwned = data.previous_date
    ? Math.floor((new Date(data.sold_date) - new Date(data.previous_date)) / (365.25 * 24 * 60 * 60 * 1000))
    : null

  return (
    <section className="detail-panel">
      <div className="detail-panel__hero">
        <div>
          <div className="detail-panel__eyebrow">Selected Property</div>
          <h2>{data.address}</h2>
          <p>
            {[titleCase(data.town || ""), data.postcode].filter(Boolean).join(" • ")}
          </p>
        </div>
        <div className={`detail-panel__badge detail-panel__badge--${getStatusTone(data.drop_percent)}`}>
          <span>Price drop</span>
          <strong>{formatPrice(data.drop_amount)}</strong>
          <em>{data.drop_percent.toFixed(1)}%</em>
        </div>
      </div>

      <div className="detail-grid">
        <div className="detail-card">
          <span className="detail-card__label">Property Type</span>
          <strong>{titleCase(data.property_type)}</strong>
          <span>{yearsOwned == null ? "Previous sale unknown" : `${yearsOwned} years between sales`}</span>
        </div>
        <div className="detail-card">
          <span className="detail-card__label">Previous Sale</span>
          <strong>{formatPrice(data.previous_price)}</strong>
          <span>{formatDate(data.previous_date)}</span>
        </div>
        <div className="detail-card">
          <span className="detail-card__label">Current Sale</span>
          <strong>{formatPrice(data.current_price)}</strong>
          <span>{formatDate(data.sold_date)}</span>
        </div>
        <div className="detail-card">
          <span className="detail-card__label">Address</span>
          <strong>{buildAddressParts(data).join(", ")}</strong>
          <span>{[titleCase(data.town || ""), data.postcode].filter(Boolean).join(" • ")}</span>
        </div>
      </div>
    </section>
  )
}

export default function App() {
  const gridRef = useRef(null)
  const [drops, setDrops] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const [total, setTotal] = useState(0)
  const [lastSync, setLastSync] = useState(null)
  const [selectedDrop, setSelectedDrop] = useState(null)
  const [quickSearch, setQuickSearch] = useState("")
  const [filters, setFilters] = useState({
    town: "",
    type: "",
    min_pct: "",
    postcode: "",
  })

  const columnDefs = useMemo(() => ([
    {
      field: "address",
      headerName: "Property",
      flex: 2.2,
      minWidth: 280,
      cellRenderer: AddressCellRenderer,
    },
    {
      field: "property_type",
      headerName: "Type",
      width: 150,
      cellRenderer: PropertyTypeRenderer,
    },
    {
      colId: "previous_sale",
      headerName: "Previous Sale",
      width: 165,
      cellRenderer: PreviousSaleRenderer,
      sortable: false,
    },
    {
      colId: "current_sale",
      headerName: "Current Sale",
      width: 165,
      cellRenderer: SaleHistoryRenderer,
      sortable: false,
    },
    {
      field: "drop_amount",
      headerName: "Change",
      flex: 1.2,
      minWidth: 180,
      cellRenderer: DropRenderer,
      comparator: (a, b) => a - b,
    },
  ]), [])

  const defaultColDef = useMemo(() => ({
    resizable: false,
    sortable: true,
    filter: false,
  }), [])

  async function fetchDrops(searchFilters) {
    setLoading(true)
    setError(null)
    setSelectedDrop(null)

    const params = new URLSearchParams()
    params.set("limit", PAGE_SIZE)
    params.set("offset", 0)
    if (searchFilters.town) params.set("town", searchFilters.town)
    if (searchFilters.type) params.set("type", searchFilters.type)
    if (searchFilters.min_pct) params.set("min_pct", searchFilters.min_pct)
    if (searchFilters.postcode) params.set("postcode", searchFilters.postcode)

    try {
      const res = await fetch(`${API}/drops?${params}`)
      const data = await res.json()

      if (data.error) {
        setError(data.error)
        setDrops([])
        setTotal(0)
      } else {
        setDrops(data.drops || [])
        setTotal(data.total || 0)
      }
    } catch (fetchError) {
      setError("Failed to load price drops")
      setDrops([])
      setTotal(0)
    } finally {
      setLoading(false)
    }
  }

  async function fetchHealth() {
    try {
      const res = await fetch(`${API}/health`)
      const data = await res.json()
      if (data.last_sync) {
        setLastSync(data.last_sync)
      }
    } catch (fetchError) {
      console.error("Failed to fetch health", fetchError)
    }
  }

  useEffect(() => {
    fetchDrops(filters)
    fetchHealth()
  }, [])

  useEffect(() => {
    if (gridRef.current?.api) {
      gridRef.current.api.setGridOption("quickFilterText", quickSearch)
    }
  }, [quickSearch])

  function updateFilters(nextPatch) {
    const nextFilters = { ...filters, ...nextPatch }
    setFilters(nextFilters)
    fetchDrops(nextFilters)
  }

  const topTown = drops[0]?.town ? titleCase(drops[0].town) : "Greater Manchester"

  return (
    <div className="page-shell">
      <div className="page-glow page-glow--one" />
      <div className="page-glow page-glow--two" />

      <main className="layout">
        <section className="hero-card">
          <div className="hero-card__copy">
            <span className="hero-card__eyebrow">HM Land Registry resale tracker</span>
            <h1>Manchester Price Drop</h1>
            <p>
              Browse homes across Greater Manchester that sold for less than their previous
              registered sale, then filter down to the strongest price corrections.
            </p>
          </div>

          <div className="hero-card__stats">
            <StatCard
              label="Tracked Drops"
              value={formatNumber(total)}
              hint="Current filtered result set"
            />
            <StatCard
              label="Coverage"
              value="9 towns"
              hint={`Most recent results currently surface ${topTown}`}
            />
            <StatCard
              label="Last Sync"
              value={lastSync ? formatDate(lastSync.ran_at) : "Pending"}
              hint={lastSync?.status === "success" ? "Latest import completed" : "Waiting for sync data"}
            />
          </div>
        </section>

        <section className="inventory-shell">
          <div className="inventory-shell__topbar">
            <FilterTabs
              value={filters.min_pct}
              onChange={(value) => updateFilters({ min_pct: value })}
            />

            <label className="search-input">
              <svg viewBox="0 0 16 16" aria-hidden="true">
                <path d="M11.4 10.4 15 14m-1-7a5 5 0 1 1-10 0 5 5 0 0 1 10 0Z" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
              </svg>
              <input
                type="text"
                placeholder="Search address, town or postcode"
                value={quickSearch}
                onChange={(event) => setQuickSearch(event.target.value)}
              />
            </label>
          </div>

          <div className="inventory-shell__filters">
            <select value={filters.town} onChange={(event) => updateFilters({ town: event.target.value })}>
              <option value="">All Towns</option>
              {TOWNS.map((town) => (
                <option key={town} value={town}>{titleCase(town)}</option>
              ))}
            </select>

            <select value={filters.type} onChange={(event) => updateFilters({ type: event.target.value })}>
              {TYPES.map((option) => (
                <option key={option.value} value={option.value}>{option.label}</option>
              ))}
            </select>

            <input
              type="text"
              placeholder="Postcode prefix"
              value={filters.postcode}
              onChange={(event) => setFilters({ ...filters, postcode: event.target.value.toUpperCase() })}
              onKeyDown={(event) => {
                if (event.key === "Enter") updateFilters({ postcode: event.currentTarget.value.toUpperCase() })
              }}
            />

            <button type="button" onClick={() => updateFilters({ postcode: filters.postcode.toUpperCase() })}>
              Apply
            </button>
          </div>

          {error && <div className="error-banner">{error}</div>}

          <div className="inventory-shell__meta">
            <div>
              <strong>{formatNumber(total)}</strong> price drops
            </div>
            <div>{loading ? "Refreshing results..." : "Click a row to inspect the full sale comparison"}</div>
          </div>

          <div className="ag-theme-quartz inventory-grid">
            <AgGridReact
              ref={gridRef}
              rowData={drops}
              columnDefs={columnDefs}
              defaultColDef={defaultColDef}
              rowHeight={76}
              headerHeight={46}
              animateRows
              pagination
              paginationPageSize={PAGE_SIZE}
              suppressCellFocus
              loading={loading}
              onRowClicked={(event) => {
                if (!event.data) return
                setSelectedDrop(selectedDrop?.id === event.data.id ? null : event.data)
              }}
              overlayLoadingTemplate={'<span class="grid-overlay">Loading the latest price drops…</span>'}
              overlayNoRowsTemplate={'<span class="grid-overlay">No price drops matched those filters.</span>'}
            />
          </div>

          <DetailPanel data={selectedDrop} />
        </section>

        <footer className="page-footer">
          Data from HM Land Registry Price Paid Data. Refreshed monthly and filtered to Greater Manchester resales.
        </footer>
      </main>
    </div>
  )
}
