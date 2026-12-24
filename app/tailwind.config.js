// Builds static/tailwind.css, the only Tailwind classes the page uses.
// The page used Tailwind's CDN script before 0.18.3; this is the same version
// with its default settings, served from the app so no outside script runs.
//
// After adding or changing Tailwind classes, rebuild (needs Node.js):
//   npx tailwindcss@3.4.17 -c tailwind.config.js -i tailwind.input.css -o static/tailwind.css --minify
module.exports = {
  content: ['./templates/**/*.html', './static/**/*.js'],
};
