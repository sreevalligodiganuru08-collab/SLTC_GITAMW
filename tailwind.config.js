/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,jsx}'],
  theme: {
    extend: {
      colors: {
        sltc: {
          warmWhite: '#FFFEFA',
          ivory: '#F8F5EC',
          softGold: '#EAC66D',
          gold: '#C99A35',
          navy: '#102A52',
          deepNavy: '#071B3A',
          white: '#FFFFFF',
          softBlue: '#EAF1FA',
        },
      },
      fontFamily: {
        display: ['Manrope', 'sans-serif'],
        sans: ['DM Sans', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
