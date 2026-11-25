"""Punkt wejścia: `python -m collector` (uruchamiane z katalogu głównego repo)."""

import logging


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("collector")
    # TODO: pobieranie danych z API finansowego i zapis do PostgreSQL (kolejne etapy).
    log.info("Collector - szkielet. Pobieranie danych nie jest jeszcze zaimplementowane.")


if __name__ == "__main__":
    main()
