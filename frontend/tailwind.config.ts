import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./lib/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Deep charcoal ground, warm ivory paper, muted manuscript brown.
        ink: {
          950: "#100F0C",
          900: "#17150F",
          850: "#1C1A14",
          800: "#22201A",
          700: "#2C2921",
          600: "#3A362C",
          500: "#4E493D",
        },
        paper: {
          50: "#FAF6EC",
          100: "#F4EFE2",
          200: "#EAE3D2",
          300: "#DCD3BE",
          400: "#C7BBA1",
          500: "#A99B7E",
        },
        manuscript: {
          300: "#B08D64",
          400: "#9A7550",
          500: "#84613F",
          600: "#6B4E33",
          700: "#543D28",
        },
        rust: {
          400: "#B0663A",
          500: "#9A552D",
          600: "#7E4524",
        },
        sage: {
          400: "#7C8A62",
          500: "#64714E",
          600: "#4F5B3E",
        },
      },
      fontFamily: {
        serif: ["Georgia", "'Iowan Old Style'", "'Times New Roman'", "serif"],
        sans: [
          "-apple-system",
          "BlinkMacSystemFont",
          "'Segoe UI'",
          "Roboto",
          "'Helvetica Neue'",
          "Arial",
          "sans-serif",
        ],
        mono: [
          "'Cascadia Mono'",
          "'SF Mono'",
          "Menlo",
          "Consolas",
          "'Liberation Mono'",
          "monospace",
        ],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem" }],
      },
      boxShadow: {
        card: "0 1px 2px rgba(16, 15, 12, 0.06), 0 8px 24px -16px rgba(16, 15, 12, 0.35)",
        "card-dark": "0 1px 0 rgba(255, 252, 244, 0.04), 0 16px 40px -28px rgba(0, 0, 0, 0.9)",
      },
      keyframes: {
        "fade-up": {
          from: { opacity: "0", transform: "translateY(6px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        shimmer: {
          from: { backgroundPosition: "-400px 0" },
          to: { backgroundPosition: "400px 0" },
        },
      },
      animation: {
        "fade-up": "fade-up 0.35s ease-out both",
        shimmer: "shimmer 1.4s linear infinite",
      },
    },
  },
  plugins: [],
};

export default config;
