import type { Config } from "tailwindcss";
const config: Config = { content: ["./src/**/*.{js,ts,jsx,tsx,mdx}"], theme: { extend: { colors: { forest: "#153b2e", moss: "#d9e8df", ink: "#17231e", paper: "#f5f7f4" } } }, plugins: [] };
export default config;
