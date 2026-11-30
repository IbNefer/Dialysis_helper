// La web llama a /api/... en su mismo origen y Next lo reenvía al backend Django.
// Así la cookie HttpOnly del refresh y la de CSRF funcionan sin CORS, en local y en producción.
const BACKEND_URL = (process.env.BACKEND_URL || 'http://localhost:8000').replace(/\/$/, '')

/** @type {import('next').NextConfig} */
const nextConfig = {
  // Django usa rutas con barra final (/api/accounts/me/): Next no debe quitarla con un 308.
  // Carpeta de compilación configurable (permite una segunda copia local, p. ej. para capturas).
  distDir: process.env.NEXT_DIST_DIR || '.next',
  skipTrailingSlashRedirect: true,
  images: { unoptimized: true },
  async rewrites() {
    // `:path*` pierde la barra final: la primera regla la conserva (Django la exige en POST).
    return [
      { source: '/api/:path*/', destination: `${BACKEND_URL}/api/:path*/` },
      { source: '/api/:path*', destination: `${BACKEND_URL}/api/:path*` },
    ]
  },
}

export default nextConfig
