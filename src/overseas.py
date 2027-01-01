"""Big companies on exchanges outside the US. Each one has a saved copy in data/backup.json.

The list is picked by hand, because Yahoo's own "biggest in Germany" starts with Apple: most
exchanges also list foreign companies. Picked in January 2027 from the biggest companies based
in each country, plus a few well-known Canadian ones.
"""

# Yahoo's ending for the exchange -> the tickers, without that ending.
_BY_EXCHANGE = {
    "TO": """RY TD SHOP ENB BN BMO BNS CNQ CM BAM CP CNR TRP MFC SU AEM WPM TRI ABX ATD CSU NA IMO L GWO FNV
             CVE WCN DOL FFH POW SLF IFC NTR BCE T FTS CCO TECK-B QSR CLS ATZ AC BBD-B RCI-B MG""",  # Toronto
    "T": """7203 8306 6501 9984 6758 9983 6098 8316 6857 8058 6861 8411 8035 8766 8001 9432 285A 8031 9434
            7011 4519 4502 7974 2914 6503 9433 4063 6981 6701 7741 7267 6702 6752 6367 4568""",  # Tokyo
    "L": """SHEL AZN HSBA RR ULVR RIO BATS BP GSK BA NG GLEN REL BARC LLOY LSEG NWG DGE STAN AAL SSE TSCO
            RKT HLN ANTO VOD IMB EXPN III PRU AV CPG""",  # London
    "DE": """SAP SIE ALV DTE ENR MUV2 RHM IFX MBG BMW VOW3 BAS DBK ADS DHL EOAN RWE BAYN HEN3 P911 MRK CBK
             HNR1""",  # Frankfurt
    "PA": "MC OR RMS TTE SAN AIR SU SAF AI BNP CS EL DG HO GLE BN KER ENGI DSY ACA",  # Paris
    "HK": """0700 9988 0941 1299 0005 1810 3690 1211 0388 2318 0883 0857 9999 9618 1398 0939 3988
             9888""",  # Hong Kong
    "AX": "BHP CBA CSL WBC NAB ANZ WES GMG TLS WOW",  # Sydney
    "SW": "NESN ROP NOVN UBSG ZURN ABBN CFR LONN",  # Zurich
    "AS": "ASML INGA PRX HEIA AD ADYEN PHIA",  # Amsterdam
    "NS": "RELIANCE HDFCBANK TCS INFY ICICIBANK BHARTIARTL SBIN",  # Mumbai
    "MI": "RACE ENEL UCG ISP ENI",  # Milan
    "MC": "ITX SAN IBE BBVA",  # Madrid
    "KS": "005930 000660 005380",  # Seoul
    "TW": "2330 2317 2454",  # Taipei
    "ST": "VOLV-B ERIC-B",  # Stockholm
    "CO": "NOVO-B",  # Copenhagen
}

OVERSEAS = [f"{ticker}.{ending}" for ending, tickers in _BY_EXCHANGE.items() for ticker in tickers.split()]
