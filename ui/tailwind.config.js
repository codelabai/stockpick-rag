/** stockpick-rag Tailwind 설정 — Streamlit 위에 얹으므로 preflight(전역 리셋)는 끄고, ui/*.py 의 클래스만 생성한다.
 *  빌드: npm run build:css  →  ui/tailwind.css (커밋 대상)
 *  주의: 클래스 이름은 파이썬 문자열에 '완전한 형태'로 써야 스캔된다(f"bg-{tone}" 같은 조합 금지 — sp_kit.TONE 같은 맵을 쓸 것). */
module.exports = {
  content: ["./ui/**/*.py"],
  corePlugins: { preflight: false, container: false },
  theme: {
    extend: {
      colors: {
        navy: { DEFAULT: "#0b1730", 2: "#13244a", 3: "#1d3463", deep: "#070f22" },  // 리서치 터미널
        ink: "#121a2b",
        sub: "#5b6782",
        muted: "#8d97ad",
        line: "#e3e7ef",
        paper: "#f5f6f9",
        ivory: "#fbf9f4",                                                            // 리포트 지면
        gold: { DEFAULT: "#e8a317", dark: "#a86f04", soft: "#fdf3dc", light: "#f2b33d" },
        up: { DEFAULT: "#e5384b", soft: "#fdeaec" },                                 // 상승(빨강) — 국내 시세 관례
        down: { DEFAULT: "#2f6fec", soft: "#e8effd" },                               // 하락(파랑)
        ok: { DEFAULT: "#12a67a", soft: "#e2f6ef" },
        violet: { DEFAULT: "#7c4dcc", soft: "#f1ebfb" },
      },
      fontFamily: {
        sans: ['"Pretendard Variable"', "Pretendard", "-apple-system", "system-ui", "sans-serif"],
        display: ['"Noto Serif KR"', '"Pretendard Variable"', "serif"],
        mono: ['"JetBrains Mono"', '"Pretendard Variable"', "Pretendard", "ui-monospace", "monospace"],
      },
      boxShadow: {
        soft: "0 2px 14px rgba(11,23,48,.06)",
        lift: "0 24px 54px -20px rgba(11,23,48,.42)",
      },
      maxWidth: { site: "1240px" },
    },
  },
};
