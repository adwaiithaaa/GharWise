/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        forest: {
          50: '#EEF6F1',
          100: '#D8EBE0',
          200: '#B5D9C3',
          300: '#85C09D',
          400: '#53A376',
          500: '#2E8356',
          600: '#236B45',
          700: '#1C5537',
          800: '#16432C',
          900: '#113523',
        },
        cream: {
          50: '#FDFCF9',
          100: '#FAF7EF',
          200: '#F3EDE0',
          300: '#E8DFCC',
        },
        sage: {
          50: '#F2F7F3',
          100: '#E6F0E8',
          200: '#CDE2D2',
          600: '#557B62',
        },
        terracotta: {
          50: '#FDF4EE',
          100: '#FAE4D4',
          500: '#D97B48',
          600: '#C06232',
        },
        butter: {
          50: '#FEFBF0',
          100: '#FCF3D2',
          500: '#D6A128',
        },
        skysoft: {
          50: '#F2F7FB',
          100: '#E1EEF8',
          500: '#4A8BB8',
        },
      },
      fontFamily: {
        sans: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', 'sans-serif'],
        display: ['"Plus Jakarta Sans"', 'Inter', 'system-ui', 'sans-serif'],
      },
      boxShadow: {
        card: '0 2px 12px -2px rgba(35, 107, 69, 0.06), 0 1px 3px 0 rgba(28, 35, 31, 0.04)',
        soft: '0 8px 28px -6px rgba(35, 107, 69, 0.10)',
      },
    },
  },
  plugins: [],
};
