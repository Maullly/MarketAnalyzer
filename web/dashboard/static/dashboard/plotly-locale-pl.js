// Polski język wykresów Plotly: nazwy miesięcy i dni, format liczb oraz podpowiedzi paska narzędzi.
// Ładowany po bibliotece Plotly, a przed wykresami, które wskazują go w konfiguracji.
Plotly.register({
    moduleType: "locale",
    name: "pl",
    dictionary: {
        "Autoscale": "Dopasuj skalę",
        "Box Select": "Zaznacz prostokątem",
        "Compare data on hover": "Porównaj dane po najechaniu",
        "Double-click on legend to isolate one trace": "Kliknij dwukrotnie legendę, aby wyróżnić jedną serię",
        "Double-click to zoom back out": "Kliknij dwukrotnie, aby oddalić",
        "Download plot": "Pobierz wykres",
        "Download plot as a png": "Pobierz wykres jako PNG",
        "Lasso Select": "Zaznacz lassem",
        "Pan": "Przesuń",
        "Reset axes": "Przywróć osie",
        "Show closest data on hover": "Pokaż najbliższe dane po najechaniu",
        "Snapshot succeeded": "Zapisano obraz",
        "Taking snapshot - this may take a few seconds": "Zapisywanie obrazu - to może potrwać kilka sekund",
        "Toggle Spike Lines": "Linie pomocnicze",
        "Zoom": "Powiększ obszar",
        "Zoom in": "Przybliż",
        "Zoom out": "Oddal",
        "close:": "zamknięcie:",
        "high:": "maks.:",
        "low:": "min.:",
        "open:": "otwarcie:"
    },
    format: {
        days: ["niedziela", "poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota"],
        shortDays: ["nd", "pn", "wt", "śr", "cz", "pt", "sb"],
        months: ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec", "sierpień", "wrzesień",
            "październik", "listopad", "grudzień"],
        shortMonths: ["sty", "lut", "mar", "kwi", "maj", "cze", "lip", "sie", "wrz", "paź", "lis", "gru"],
        date: "%d.%m.%Y",
        decimal: ",",
        thousands: " "
    }
});
