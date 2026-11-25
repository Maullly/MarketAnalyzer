"""Punkt wejścia collectora: `python -m collector`, uruchamiane z katalogu głównego repozytorium."""

import logging


def main() -> None:
    """Uruchamia jeden przebieg pobierania danych (na razie tylko loguje start)."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    log = logging.getLogger("collector")
    # TODO pobieranie notowań z API finansowego i zapis do PostgreSQL
    log.info("Collector - szkielet. Pobieranie danych nie jest jeszcze zaimplementowane.")


if __name__ == "__main__":
    main()
