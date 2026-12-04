# Vantage Gate — oferta pilota dla partnera projektowego v0.1

**Status:** szkic handlowy do wykorzystania po osiągnięciu minimalnej gotowości technicznej. Nie jest ofertą gwarantującą działanie produkcyjne.

## Cel

Sprawdzić na jednym rzeczywistym przepływie klienta, czy Vantage potrafi przechwycić akcje agenta AI przed ich wykonaniem, zastosować polityki klienta, skierować wrażliwe operacje do zatwierdzenia przez człowieka i pozostawić użyteczny ślad audytowy.

## Zakres pilota

- 1 przepływ biznesowy;
- do 2 agentów AI;
- do 5 jawnie zarejestrowanych narzędzi/API;
- środowisko testowe lub sandbox klienta;
- polityka ALLOW / HUMAN_APPROVAL / BLOCK;
- maksymalnie 10 uzgodnionych scenariuszy testowych, w tym scenariusze negatywne;
- demonstracja panelu zatwierdzeń i raport końcowy.

## Rezultaty dla klienta

1. Mapa przepływu agenta, narzędzi i skutków ubocznych.
2. Zestaw reguł kontrolnych i lista operacji wymagających zatwierdzenia.
3. Działająca integracja testowa w uzgodnionym zakresie.
4. Raport z testów poprawnych, blokowanych i kierowanych do zatwierdzenia.
5. Lista ograniczeń, ryzyk i warunków ewentualnego wdrożenia produkcyjnego.

## Zasady bezpieczeństwa

- Żadne testy nie wykonują rzeczywistych płatności, przelewów, operacji giełdowych ani nieodwracalnych zapisów.
- Testowe narzędzia kierują zapisy do sandboxa albo atrapy kontrolowanej przez klienta.
- Nie przyjmujemy haseł, kluczy API ani pełnych zbiorów danych klienta w zwykłym czacie lub repozytorium.
- Zakres integracji jest allowlistą; nie wykonujemy dowolnego shell/kodu.
- Pilot nie jest certyfikacją, audytem zgodności ani gwarancją wykrycia wszystkich ataków.

## Czas i cena — hipoteza

- czas: 2–4 tygodnie od zapewnienia środowiska testowego i uzgodnionego dostępu;
- proponowana cena: 1 500–3 000 EUR netto;
- płatność etapowa: 50% po podpisaniu zakresu i 50% po przekazaniu raportu;
- ewentualna subskrypcja i wdrożenie produkcyjne są wyceniane osobno po pilocie.

Cena jest hipotezą do walidacji z klientami. Nie publikować jej jako oficjalnego cennika bez zatwierdzenia kosztów i gotowości produktu.

## Kryteria sukcesu

- wszystkie wywołania objętych zakresem narzędzi przechodzą przez adapter;
- żaden scenariusz negatywny nie powoduje niezatwierdzonego skutku ubocznego;
- poprawne akcje kończą się oczekiwaną decyzją według uzgodnionej polityki;
- zatwierdzenie dotyczy dokładnej akcji i nie może zostać ponownie wykorzystane;
- zdarzenia są możliwe do odtworzenia po correlation ID;
- klient otrzymuje raport z wynikami i ograniczeniami.

## Czego pilot nie obejmuje

- wdrożenia dla całej firmy;
- wielodostępnego SaaS;
- autonomicznego wykonywania operacji finansowych;
- monitoringu wszystkich agentów w organizacji;
- 24/7 supportu i SLA;
- zapewnienia zgodności z AI Act, ISO 42001 lub innym standardem.

## Warunek rozpoczęcia sprzedaży pilota

Pilot może zostać sprzedany dopiero po zaliczeniu release gate: trwały audit, izolacja tenantów, approval flow, adapter z testami obejścia, fail-closed i odtworzenie instalacji w czystym środowisku. Przed tym momentem można prowadzić rozmowy discovery i rekrutować partnerów projektowych, ale nie wolno przedstawiać prototypu jako działającej ochrony produkcyjnej.
