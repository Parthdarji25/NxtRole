import type { MetadataRoute } from "next";

/** Lets NxtRole be installed on a phone, which phone alerts need (FR-088). */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "NxtRole",
    short_name: "NxtRole",
    description: "A personal AI job-search agent for India.",
    start_url: "/today",
    scope: "/",
    display: "standalone",
    background_color: "#F4F1EA",
    theme_color: "#F4F1EA",
    icons: [
      { src: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { src: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
      {
        src: "/icons/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
  };
}
