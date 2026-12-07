<svg xmlns="http://www.w3.org/2000/svg" width="512" height="512" viewBox="0 0 512 512">
  <!-- Managed by plurnk-omarchy ({§papercraft-icon}) — Papercraft icon template for plurnk.desktop (`Icon=plurnk`). -->
  <title>Plurnk</title>
  <desc>Plurnk's bespectacled hamster with bow in an Omarchy Papercraft window tile.</desc>
  <defs>
    <linearGradient id="main" x1="0" y1="0" x2="1" y2="1">
      <stop stop-color="{{ icon_main }}"/>
      <stop offset="1" stop-color="{{ icon_main_end }}"/>
    </linearGradient>
  </defs>
  <g transform="translate(256 256) scale(1.2) translate(-256 -256)">
    <!-- Papercraft window card & hard shadow -->
    <rect x="76" y="92" width="360" height="328" rx="22" fill="{{ icon_shadow }}" transform="translate(0 8)"/>
    <rect x="76" y="92" width="360" height="328" rx="22" fill="{{ icon_body }}" stroke="{{ icon_edge }}" stroke-width="3"/>
    <!-- Bespectacled hamster & bow -->
    <g transform="translate(116 118) scale(2.1875)">
      <!-- Hard drop shadow -->
      <g fill="{{ icon_shadow }}" transform="translate(0 3.6)">
        <circle cx="28" cy="34" r="18"/>
        <circle cx="100" cy="34" r="18"/>
        <path d="M22 68C22 41 40 28 64 28C88 28 106 41 106 68C106 96 89 112 64 112C39 112 22 96 22 68Z"/>
      </g>
      <!-- Outer ears & fur silhouette -->
      <circle cx="28" cy="34" r="18" fill="url(#main)"/>
      <circle cx="100" cy="34" r="18" fill="url(#main)"/>
      <circle cx="29" cy="35" r="9" fill="{{ icon_paper }}"/>
      <circle cx="99" cy="35" r="9" fill="{{ icon_paper }}"/>
      <path d="M22 68C22 41 40 28 64 28C88 28 106 41 106 68C106 96 89 112 64 112C39 112 22 96 22 68Z" fill="url(#main)"/>
      <!-- Muzzle / cheeks paper cutout -->
      <path d="M36 86C36 72 47 64 64 64C81 64 92 72 92 86C92 101 80 110 64 110C48 110 36 101 36 86Z" fill="{{ icon_paper }}"/>
      <!-- Signature bow in icon_mark -->
      <g fill="{{ icon_mark }}" stroke="{{ icon_ink }}" stroke-width="2.2" stroke-linejoin="round">
        <path d="M63 26C55 20 45 14 42 19C40 24 41 33 45 37C49 39 57 32 63 29Z"/>
        <path d="M65 26C73 20 83 14 86 19C88 24 87 33 83 37C79 39 71 32 65 29Z"/>
        <rect x="59.5" y="22.5" width="9" height="10" rx="3"/>
      </g>
      <!-- Glasses & eyes -->
      <rect x="33" y="53" width="25" height="19" rx="5" fill="{{ icon_paper }}" stroke="{{ icon_ink }}" stroke-width="4"/>
      <rect x="70" y="53" width="25" height="19" rx="5" fill="{{ icon_paper }}" stroke="{{ icon_ink }}" stroke-width="4"/>
      <path d="M58 61Q64 57 70 61M33 59L25 56M95 59L103 56" fill="none" stroke="{{ icon_ink }}" stroke-width="4" stroke-linecap="round"/>
      <circle cx="45.5" cy="62.5" r="4.2" fill="{{ icon_ink }}"/>
      <circle cx="82.5" cy="62.5" r="4.2" fill="{{ icon_ink }}"/>
      <!-- Nose & whiskers -->
      <path d="M59 84Q64 81 69 84Q67 89 64 89Q61 89 59 84Z" fill="{{ icon_ink }}"/>
      <path d="M64 89V94M56 93Q60 97 64 94Q68 97 72 93" fill="none" stroke="{{ icon_ink }}" stroke-width="2.8" stroke-linecap="round"/>
    </g>
  </g>
</svg>
