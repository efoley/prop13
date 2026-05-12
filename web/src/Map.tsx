import { useEffect, useRef, useState } from 'react'
import maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'

const MIN_PARCEL_ZOOM = 13
const FETCH_LIMIT = 25_000
const SF_CENTER: [number, number] = [-122.43, 37.77]

interface ParcelProps {
  id: string
  county: string
  apn: string
  address: string | null
  assessed_value_total: number | null
  use_description: string | null
}

interface ParcelResponse extends GeoJSON.FeatureCollection<GeoJSON.Point, ParcelProps> {
  truncated: boolean
  count: number
}

const EMPTY_FC: GeoJSON.FeatureCollection<GeoJSON.Point, ParcelProps> = {
  type: 'FeatureCollection',
  features: [],
}

export default function Map() {
  const containerRef = useRef<HTMLDivElement | null>(null)
  const [status, setStatus] = useState<string>('initializing…')

  useEffect(() => {
    if (!containerRef.current) return

    const map = new maplibregl.Map({
      container: containerRef.current,
      style: 'https://tiles.openfreemap.org/styles/liberty',
      center: SF_CENTER,
      zoom: 12,
      minZoom: 9,
      maxZoom: 18,
    })

    map.addControl(new maplibregl.NavigationControl(), 'top-right')
    map.addControl(new maplibregl.ScaleControl(), 'bottom-left')

    const popup = new maplibregl.Popup({ closeButton: true, closeOnClick: true })
    let abortCtrl: AbortController | null = null

    async function fetchParcels() {
      const source = map.getSource('parcels') as maplibregl.GeoJSONSource | undefined
      if (!source) return

      const zoom = map.getZoom()
      if (zoom < MIN_PARCEL_ZOOM) {
        source.setData(EMPTY_FC)
        setStatus(`zoom in to z≥${MIN_PARCEL_ZOOM} to load parcels (current ${zoom.toFixed(1)})`)
        return
      }

      const b = map.getBounds()
      const bbox = `${b.getWest()},${b.getSouth()},${b.getEast()},${b.getNorth()}`

      abortCtrl?.abort()
      abortCtrl = new AbortController()
      setStatus('loading…')
      try {
        const res = await fetch(`/api/parcels?bbox=${bbox}&limit=${FETCH_LIMIT}`, {
          signal: abortCtrl.signal,
        })
        if (!res.ok) {
          setStatus(`error ${res.status}`)
          return
        }
        const data: ParcelResponse = await res.json()
        source.setData(data)
        setStatus(
          `${data.count.toLocaleString()} parcels` +
            (data.truncated ? ' (truncated — zoom in for more)' : ''),
        )
      } catch (e) {
        if ((e as Error).name !== 'AbortError') {
          setStatus(`fetch error: ${(e as Error).message}`)
        }
      }
    }

    map.on('load', () => {
      map.addSource('parcels', { type: 'geojson', data: EMPTY_FC })
      map.addLayer({
        id: 'parcels-circle',
        type: 'circle',
        source: 'parcels',
        paint: {
          'circle-radius': [
            'interpolate', ['linear'], ['zoom'],
            14, 2,
            18, 6,
          ],
          'circle-color': [
            'case',
            ['<', ['coalesce', ['get', 'assessed_value_total'], 0], 500_000], '#2ca02c',
            ['<', ['coalesce', ['get', 'assessed_value_total'], 0], 2_000_000], '#ff7f0e',
            '#d62728',
          ],
          'circle-opacity': 0.7,
          'circle-stroke-color': '#fff',
          'circle-stroke-width': 0.5,
        },
      })

      map.on('click', 'parcels-circle', (e) => {
        const feat = e.features?.[0]
        if (!feat) return
        const p = feat.properties as ParcelProps
        const coords = (feat.geometry as GeoJSON.Point).coordinates as [number, number]
        const value =
          p.assessed_value_total != null
            ? `$${Number(p.assessed_value_total).toLocaleString()}`
            : '—'
        popup
          .setLngLat(coords)
          .setHTML(
            `<div style="font:12px/1.4 system-ui,sans-serif;min-width:180px">
              <div style="font-weight:600;margin-bottom:4px">${p.use_description ?? ''}</div>
              <div>${p.address ?? ''}</div>
              <div style="margin-top:6px"><b>Assessed:</b> ${value}</div>
              <div style="color:#888"><b>APN:</b> ${p.county}/${p.apn}</div>
            </div>`,
          )
          .addTo(map)
      })
      map.on('mouseenter', 'parcels-circle', () => {
        map.getCanvas().style.cursor = 'pointer'
      })
      map.on('mouseleave', 'parcels-circle', () => {
        map.getCanvas().style.cursor = ''
      })

      fetchParcels()
    })

    map.on('moveend', fetchParcels)

    return () => {
      abortCtrl?.abort()
      map.remove()
    }
  }, [])

  return (
    <div style={{ position: 'relative', width: '100%', height: '100%' }}>
      <div ref={containerRef} style={{ width: '100%', height: '100%' }} />
      <div
        style={{
          position: 'absolute',
          top: 12,
          left: 12,
          padding: '6px 10px',
          background: 'rgba(255,255,255,0.94)',
          border: '1px solid #ccc',
          borderRadius: 4,
          font: '12px system-ui, sans-serif',
          zIndex: 1,
          pointerEvents: 'none',
          maxWidth: 320,
        }}
      >
        {status}
      </div>
    </div>
  )
}
