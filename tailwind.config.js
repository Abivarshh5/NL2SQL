/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./src/**/*.{js,jsx,ts,tsx}",
    "./electron/**/*.{js,jsx,ts,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        // Primary palette
        primary: {
          dark: "#151217",      // very dark gray/purple
          panel: "#211c24",     // dark panel background
          accent: "#a96bb7",    // muted lavender (buttons + chat bubbles)
          text: "#f1e9f4",      // very light lavender (text on dark)
        },
        // Hover & effects
        hover: {
          pink: "#d4b6da",      // lighter mauve
          glow: "#eadcf0",      // very light lavender glow
        },
        // UI elements
        divider: "#302833",     // dark gray/purple
        teal: "#a3bffa",        // soft blue/lavender
      },
      // For backwards compatibility during migration
      accentCyan: "#a3bffa",
      accentTeal: "#a3bffa",
      slateBlue: "#4A7AB8",
    },
  },
  plugins: [],
}
