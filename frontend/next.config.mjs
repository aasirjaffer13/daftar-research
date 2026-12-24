/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Self-contained server bundle for infrastructure/Dockerfile.frontend.
  output: "standalone",
  // API requests to /api/* are proxied at runtime by app/api/[...path]/route.ts,
  // which reads DAFTAR_BACKEND_URL per request (see that file for why).
};

export default nextConfig;
