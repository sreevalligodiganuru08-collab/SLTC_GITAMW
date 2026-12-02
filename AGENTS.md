# Project guidance for Codex and Antigravity

## Product direction
Build a polished, concise, single-page SLTC community website. Keep the official visual identity: deep navy, white/ivory, and restrained gold. Avoid extra sections, decorative clutter, stock-photo filler, or a full navigation menu.

## Page structure
1. Hero
2. About
3. Main activities: Courses, Bootcamps, Hackathons, Mentoring & Training
4. Vision & Mission
5. Team

The only top-level action is Login. Do not add a navigation bar or additional menu links unless explicitly requested.

## Motion and 3D
Use React Three Fiber / Three.js for the hero's ambient 3D scene, and Framer Motion for the logo reveal, page entrance, scroll reveals, and small interactions. Keep animations smooth and restrained. Respect `prefers-reduced-motion` and preserve mobile performance.

## Brand assets
Use the supplied files in `public/assets`. Do not recolor, redraw, distort, or replace the official SLTC logo. The current PNGs have a transparent background treatment for use on the navy hero; retain source proportions.

## Editing
- Main page and content data: `src/App.jsx`
- 3D scene: `src/components/Scene3D.jsx`
- Motion wrapper: `src/components/Reveal.jsx`
- Styling: `src/styles.css`
- Official images: `public/assets/`

Keep team data editable. Do not invent team photos or alter member identities. Login is currently a visual UI preview only; do not claim authentication works until a backend is connected.
