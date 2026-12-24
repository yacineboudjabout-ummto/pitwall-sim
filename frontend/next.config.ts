import type { NextConfig } from "next";

const development = process.env.NODE_ENV === "development";

// The build is a folder of static files that the Python server hands out next to its API.
// In development the two run apart, and requests for the API are passed on.
const config: NextConfig = development
  ? {
      rewrites: async () => [
        {
          source: "/api/:path*",
          destination: "http://127.0.0.1:8000/api/:path*",
        },
      ],
    }
  : { output: "export", trailingSlash: true, images: { unoptimized: true } };

export default config;
