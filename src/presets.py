"""The stocks and funds the app suggests. Each one also has a saved copy in data/backup.json."""

# Visitors save their own stocks under MY_LIST. Mine are under CREATORS_LIST.
MY_LIST = "My watchlist"
CREATORS_LIST = "Creator's list"

# Stocks and funds I follow, with a short note on what each one is.
WATCHLIST = {
    "NVDA": "Nvidia. Graphics cards for gaming, and the chips behind most AI data centers.",
    "MU": "Micron. Memory chips: the RAM and storage in phones, PCs and AI servers.",
    "VST": "Vistra. A US power company running gas, nuclear and solar plants.",
    "OKLO": "Oklo. A nuclear startup designing small reactors. No sales yet, so expect low grades.",
    "VFV.TO": "Vanguard S&P 500 index fund: 500 big US companies, in Canadian dollars.",
    "QQC.TO": "A Nasdaq 100 index fund: mostly big US tech companies, in Canadian dollars.",
    "XEQT.TO": "iShares all-equity fund: thousands of stocks worldwide in one.",
}

# Ready-made groups of tickers so people can explore without knowing symbols.
PRESETS = {
    CREATORS_LIST: list(WATCHLIST),
    "Car makers": ["TSLA", "F", "GM", "TM", "RIVN", "HMC"],
    "Gaming": ["NVDA", "AMD", "SONY", "NTDOY", "TTWO", "RBLX"],
    "Big tech": ["AAPL", "MSFT", "GOOGL", "AMZN", "META"],
    "Everyday brands": ["KO", "PEP", "PG", "WMT", "MCD", "NKE"],
}
