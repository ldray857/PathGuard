import 'leaflet'

declare module 'leaflet' {
  namespace Symbol {
    function arrowHead(options?: {
      pixelSize?: number
      polygon?: boolean
      headAngle?: number
      pathOptions?: L.PathOptions
    }): unknown

    function dash(options?: {
      pixelSize?: number
      pathOptions?: L.PathOptions
    }): unknown
  }

  interface PolylineDecoratorPattern {
    offset?: number | string
    endOffset?: number | string
    repeat: number | string
    symbol: unknown
  }

  function polylineDecorator(
    paths: L.Polyline | L.LatLngExpression[] | L.LatLngExpression[][],
    options?: { patterns: PolylineDecoratorPattern[] }
  ): L.FeatureGroup
}
