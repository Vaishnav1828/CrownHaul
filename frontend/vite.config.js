import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  // Relative asset paths, so the site also works under /CrownHaul/ on GitHub Pages.
  base: './',
  plugins: [react()],
})
