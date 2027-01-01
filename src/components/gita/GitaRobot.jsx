// GITA, the SLTC guide: a small robot student of GITAM W. Original SVG artwork in the site's
// navy, ivory and gold: hair with a gold bow, a blazer-style dress and a college ID card on a
// lanyard. Animation (float, blink, wave, antenna glow) lives in gita.css and switches off for
// reduced motion. `mood` changes the face: idle, happy or thinking.
export default function GitaRobot({ mood = 'idle', className = '', title = 'GITA, the SLTC guide robot' }) {
  return (
    <svg
      className={`gita-robot gita-mood-${mood} ${className}`.trim()}
      viewBox="0 0 200 250"
      role="img"
      aria-label={title}
    >
      <defs>
        <linearGradient id="gita-head" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset="1" stopColor="#f3eee2" />
        </linearGradient>
        <linearGradient id="gita-screen" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#173a6e" />
          <stop offset="1" stopColor="#071b3a" />
        </linearGradient>
        <linearGradient id="gita-dress" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#1b4079" />
          <stop offset="1" stopColor="#0b2347" />
        </linearGradient>
        <linearGradient id="gita-gold" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#f3d68c" />
          <stop offset="1" stopColor="#c99a35" />
        </linearGradient>
        <radialGradient id="gita-glow">
          <stop offset="0" stopColor="#ffe7a3" stopOpacity="0.95" />
          <stop offset="1" stopColor="#ffe7a3" stopOpacity="0" />
        </radialGradient>
      </defs>

      <ellipse className="gita-shadow" cx="100" cy="238" rx="44" ry="6" />

      <g className="gita-body">
        {/* thinking dots */}
        <g className="gita-thought">
          <circle cx="150" cy="22" r="4" />
          <circle cx="163" cy="14" r="5" />
          <circle cx="178" cy="8" r="6" />
        </g>

        {/* antenna with a glowing heart */}
        <line x1="100" y1="40" x2="100" y2="20" stroke="#c99a35" strokeWidth="3" strokeLinecap="round" />
        <circle className="gita-antenna-glow" cx="100" cy="15" r="11" fill="url(#gita-glow)" />
        <path className="gita-antenna-heart" d="M100 21 C92 15 93 8 98 8 C99.6 8 100 9.4 100 10.2 C100 9.4 100.4 8 102 8 C107 8 108 15 100 21 Z" fill="url(#gita-gold)" />

        {/* hair buns */}
        <circle cx="50" cy="62" r="17" fill="#102a52" />
        <circle cx="150" cy="62" r="17" fill="#102a52" />
        <circle cx="50" cy="62" r="17" fill="none" stroke="#c99a35" strokeWidth="2" strokeDasharray="3 5" opacity="0.7" />
        <circle cx="150" cy="62" r="17" fill="none" stroke="#c99a35" strokeWidth="2" strokeDasharray="3 5" opacity="0.7" />
        {/* gold bow on the right bun */}
        <g transform="translate(160 44) rotate(18)">
          <path d="M0 0 L-12 -8 Q-15 0 -12 8 Z" fill="url(#gita-gold)" />
          <path d="M0 0 L12 -8 Q15 0 12 8 Z" fill="url(#gita-gold)" />
          <circle r="3.4" fill="#b58322" />
        </g>

        {/* head */}
        <rect x="52" y="36" width="96" height="86" rx="40" fill="url(#gita-head)" stroke="#e6cf94" strokeWidth="2" />
        {/* hair cap and fringe */}
        <path
          d="M54 80 C52 52 74 36 100 36 C126 36 148 52 146 80 C140 70 134 64 126 62 C120 70 110 66 104 60 C98 68 86 70 78 62 C68 64 60 70 54 80 Z"
          fill="#102a52"
        />
        <path d="M54 80 C53 92 55 104 60 112 C57 100 57 90 60 80 Z" fill="#102a52" />
        <path d="M146 80 C147 92 145 104 140 112 C143 100 143 90 140 80 Z" fill="#102a52" />
        <path d="M74 50 C82 44 92 42 100 42" fill="none" stroke="#2f5b98" strokeWidth="3" strokeLinecap="round" opacity="0.8" />

        {/* face screen */}
        <rect x="64" y="70" width="72" height="44" rx="20" fill="url(#gita-screen)" />
        <g className="gita-eyes">
          <g className="gita-eye gita-eye-open">
            <ellipse cx="86" cy="90" rx="6" ry="8" fill="#eaf4ff" />
            <ellipse cx="114" cy="90" rx="6" ry="8" fill="#eaf4ff" />
            <circle cx="88" cy="87" r="2.2" fill="#ffffff" />
            <circle cx="116" cy="87" r="2.2" fill="#ffffff" />
            <circle cx="85" cy="93" r="1.2" fill="#f3d68c" />
            <circle cx="113" cy="93" r="1.2" fill="#f3d68c" />
          </g>
          <g className="gita-eye gita-eye-happy" fill="none" stroke="#eaf4ff" strokeWidth="3" strokeLinecap="round">
            <path d="M80 92 Q86 84 92 92" />
            <path d="M108 92 Q114 84 120 92" />
          </g>
          {/* lashes */}
          <g stroke="#f3d68c" strokeWidth="1.6" strokeLinecap="round">
            <path d="M79 84 L76 81" />
            <path d="M121 84 L124 81" />
          </g>
        </g>
        <ellipse cx="75" cy="102" rx="5" ry="3" fill="#f4a7b9" opacity="0.75" />
        <ellipse cx="125" cy="102" rx="5" ry="3" fill="#f4a7b9" opacity="0.75" />
        <path className="gita-mouth" d="M94 102 Q100 108 106 102" fill="none" stroke="#f3d68c" strokeWidth="2.4" strokeLinecap="round" />

        {/* neck */}
        <rect x="92" y="120" width="16" height="10" rx="4" fill="#e9e1cf" />

        {/* left arm (resting), tucked under the shoulder */}
        <g className="gita-arm-left">
          <line x1="82" y1="138" x2="64" y2="180" stroke="#15366a" strokeWidth="13" strokeLinecap="round" />
          <circle cx="62" cy="184" r="7.5" fill="#f3eee2" stroke="#e6cf94" strokeWidth="1.5" />
        </g>
        {/* right arm (waving from the shoulder) */}
        <g className="gita-arm-right">
          <line x1="118" y1="138" x2="140" y2="106" stroke="#15366a" strokeWidth="13" strokeLinecap="round" />
          <circle cx="143" cy="100" r="7.5" fill="#f3eee2" stroke="#e6cf94" strokeWidth="1.5" />
        </g>

        {/* dress / blazer */}
        <path d="M76 130 Q100 124 124 130 L140 204 Q100 214 60 204 Z" fill="url(#gita-dress)" />
        <path d="M60 204 Q100 214 140 204" fill="none" stroke="#c99a35" strokeWidth="2.5" />
        {/* collar */}
        <path d="M86 129 L100 146 L93 150 L80 133 Z" fill="#fffefa" />
        <path d="M114 129 L100 146 L107 150 L120 133 Z" fill="#fffefa" />
        {/* lanyard and college ID card */}
        <path d="M89 132 L97 158 M111 132 L103 158" stroke="url(#gita-gold)" strokeWidth="2.2" strokeLinecap="round" />
        <rect x="87" y="157" width="26" height="32" rx="4" fill="#fffefa" stroke="#c99a35" strokeWidth="1.5" />
        <rect x="87" y="157" width="26" height="8" rx="3" fill="#c99a35" />
        <circle cx="100" cy="173" r="4.5" fill="#102a52" />
        <text x="100" y="186" textAnchor="middle" fontSize="6.2" fontWeight="800" fill="#102a52" fontFamily="Manrope, sans-serif">GITA</text>

        {/* legs */}
        <rect x="80" y="208" width="13" height="20" rx="6" fill="#e9e1cf" />
        <rect x="107" y="208" width="13" height="20" rx="6" fill="#e9e1cf" />
        <ellipse cx="85" cy="229" rx="10" ry="5" fill="#102a52" />
        <ellipse cx="115" cy="229" rx="10" ry="5" fill="#102a52" />
      </g>
    </svg>
  )
}
