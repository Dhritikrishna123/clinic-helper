const upstream = process.env.CLINIC_API_ORIGIN || 'http://127.0.0.1:8000'
const config = {
  poweredByHeader: false,
  devIndicators: false,
  async rewrites() {
    return [{ source:'/api/v1/:path*', destination:upstream+'/api/v1/:path*' },
            { source:'/', destination:'/en' }]
  },
  async headers() {
    return [{ source:'/:path*', headers:[
      {key:'Referrer-Policy',value:'no-referrer'},
      {key:'X-Content-Type-Options',value:'nosniff'},
      {key:'Content-Security-Policy',value:"frame-ancestors 'none'; base-uri 'self'; object-src 'none'"}
    ] }]
  }
}

export default config
