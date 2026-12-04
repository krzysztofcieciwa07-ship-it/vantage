# Vantage Gate — brief produktu komercyjnego v0.1

**Status dokumentu:** propozycja produktu i plan realizacji. Nie jest to deklaracja gotowości produkcyjnej ani oferta wdrożenia działającego już systemu.

## 1. Decyzja produktowa

AFE pozostaje szerszą wizją ekosystemu agentów. Pierwszym produktem, który ma własny problem klienta, granice i model sprzedaży, będzie **Vantage Gate** — warstwa kontroli akcji agentów AI.

**Obietnica produktu:** zanim agent AI wywoła zewnętrzne narzędzie lub API, Vantage ocenia konkretną akcję według polityki klienta. Wynik to ALLOW, HUMAN_APPROVAL albo BLOCK; każda decyzja ma identyfikator i ślad audytowy.

**Jednozdaniowy opis (EN):** *Vantage Gate checks every covered AI-agent action before it reaches your tools and APIs.*

Nie sprzedajemy „armii agentów” ani ogólnej platformy AI. Sprzedajemy kontrolę nad tym, co agenci mogą zrobić.

## 2. Klient i problem

### Pierwszy segment

- agencje automatyzacji AI wdrażające agentów dla klientów B2B;
- małe i średnie firmy SaaS z własnymi agentami lub automatyzacjami;
- zespoły operacyjne używające agentów do pracy z CRM, ticketingiem, dokumentami i API.

### Osoba kupująca

CTO, Head of AI/Automation, właściciel agencji wdrożeniowej lub osoba odpowiedzialna za bezpieczeństwo i ryzyko.

### Sytuacja zakupowa

Klient ma już agenta, który może czytać lub zmieniać dane przez API, ale kontrola opiera się głównie na promptach, szerokich tokenach dostępowych i logach oglądanych po fakcie. Potrzebuje reguł egzekwowanych przed wywołaniem narzędzia, zatwierdzenia człowieka dla działań wrażliwych i dowodu, co zostało dozwolone lub zablokowane.

## 3. Zakres MVP, który można uczciwie sprzedawać

### Funkcje obowiązkowe

1. **Action Gateway API** — przyjmuje ustrukturyzowany zamiar wykonania akcji, a nie tylko wolny tekst promptu: tenant, agent, narzędzie, operacja, zasób, kategoria danych, skrót parametrów i identyfikator korelacyjny.
2. **Deterministyczny Policy Engine** — listy dozwolonych narzędzi/operacji, ograniczenia zasobów, limity ilościowe i budżetowe, zasada domyślnej odmowy dla nieznanych operacji.
3. **Trzy decyzje** — ALLOW, HUMAN_APPROVAL, BLOCK z kodem przyczyny i wersją polityki.
4. **Human Approval** — kolejka zatwierdzeń, tożsamość zatwierdzającego, wygaśnięcie decyzji i zapis uzasadnienia.
5. **Execution Adapter** — wyłącznie dla jawnie zarejestrowanych narzędzi. Wykonuje akcję dopiero po poprawnym sprawdzeniu decyzji/capability, jej zakresu, skrótu parametrów, czasu ważności i jednorazowego nonce.
6. **Audit Store** — trwały zapis decyzji, zatwierdzeń i wyników adaptera; redakcja sekretów; wykrywanie naruszenia ciągłości łańcucha dowodowego.
7. **Cockpit** — lista agentów/narzędzi, polityki, oczekujące zatwierdzenia, oś zdarzeń, filtry i eksport raportu.
8. **SDK i integracja referencyjna** — Python SDK plus jeden adapter dla wybranego przepływu agentowego. Kolejne integracje dopiero po potwierdzeniu popytu.

### Granice bezpieczeństwa

- Domyślna odmowa, gdy nie można uwierzytelnić agenta, odczytać polityki lub zweryfikować decyzji.
- Vantage nie wykonuje dowolnego kodu, poleceń powłoki ani niekontrolowanych operacji sieciowych.
- Brak „ALLOW = wolno wszystko”. Decyzja musi być związana z konkretnym tenantem, agentem, narzędziem, operacją, zasobem, skrótem parametrów i krótkim czasem ważności.
- Żaden adapter nie może omijać bramki i wykonywać skutku ubocznego poza zarejestrowaną ścieżką.
- LLM może pomagać w opisie zdarzeń, ale nie może samodzielnie nadawać uprawnień ani zmieniać wyniku deterministycznej polityki.
- Tryb awarii: fail closed; nie wolno po cichu przechodzić na wykonanie bez kontroli.

## 4. Architektura docelowa

```
AI Agent
   |
   v
Python SDK / Tool Adapter
   |
   v
Vantage Action Gateway
   |
   +--> Identity & Tenant Boundary
   |
   +--> Deterministic Policy Engine
   |        | ALLOW
   |        | HUMAN_APPROVAL --> Human Cockpit
   |        | BLOCK
   |
   +--> Short-lived, action-bound decision/capability
   |
   v
Registered Tool Adapter --> Customer API / Tool
   |
   v
Audit Store + Cockpit
```

### Proponowany stos

- FastAPI + Pydantic: API i walidacja kontraktów;
- PostgreSQL: tenanty, polityki, approval queue i trwały audit;
- React: Cockpit;
- Python SDK: integracja z agentem;
- podpisywanie decyzji i klucze zewnętrzne: KMS/secret manager klienta lub dostawcy;
- Docker Compose: instalacja pilota; Kubernetes/VPC jako późniejszy wariant enterprise.

Technologie są propozycją architektoniczną, a nie potwierdzeniem, że wszystkie te komponenty już istnieją.

## 5. Co już istnieje — stan potwierdzony

| Element | Stan |
|---|---|
| AFE/VantageGate w `afe_vantage.py` | Kod prototypowy: heurystyki wzorców, normalizacja, prosta klasyfikacja źródła i decyzje ALLOW/HUMAN_APPROVAL/BLOCK |
| `sandbox()` | Wartość deterministyczna z SHA-256; nie jest izolowanym sandboxem i nie uruchamia kodu |
| `api.py` w PR #44 | Uwierzytelnione, tylko odczytowe API `/health`, `/readyz`, `POST /v1/evaluate` |
| Granica API w PR #44 | Jawnie `effect_authorization: NONE`; nie wykonuje narzędzi, nie wywołuje LLM i nie zezwala na skutki zewnętrzne |
| Testy PR #44 | Kontrakt API ma testy; dwa widoczne przebiegi `verify` zakończyły się sukcesem 3 grudnia 2026 |
| PR #44 | Otwarty, draft, nie scalony; nie jest wydaniem produkcyjnym |
| Persistent audit, multi-tenant, approval UI, execution adapter | Nie są potwierdzone jako gotowe w PR #44 |
| Licencja repozytorium | Brak pliku LICENSE na `main`; przed dystrybucją trzeba zdecydować o licencji i prawach do każdego komponentu |

**Ważne:** PR #44 jest bezpiecznym punktem integracji dla oceny ryzyka, ale nie jest jeszcze bramką egzekwującą politykę przed wykonaniem akcji. Nie wolno reklamować go jako runtime execution control, dopóki adapter i egzekwowanie nie przejdą testów obejścia.

## 6. Co NIE wchodzi do pierwszego wydania

- autonomiczne transfery pieniędzy, handel, płatności lub decyzje finansowe;
- wykonywanie dowolnych skryptów, shell, SQL lub kodu przesłanego przez agenta;
- własny model LLM albo trenowanie modelu;
- pełna platforma GRC lub certyfikacja zgodności;
- obietnica ochrony przed wszystkimi prompt injection i wszystkimi atakami;
- wielochmurowy system enterprise, marketplace i rozbudowana analityka predykcyjna.

## 7. Kryteria akceptacji przed pierwszym płatnym wdrożeniem

1. Każde wywołanie narzędzia objęte pilotażem przechodzi przez adapter; testy potwierdzają brak ścieżki obejścia.
2. Nieznane narzędzie, nieznana operacja, błędna tożsamość, brak polityki, niedostępny magazyn polityk lub błąd weryfikacji decyzji kończą się odmową.
3. Zatwierdzenie jest przypisane do człowieka i konkretnej akcji; nie może zostać ponownie wykorzystane dla innych parametrów.
4. Testy obejmują replay, modyfikację parametrów, cross-tenant access, wygaśnięcie tokenu i wyłączenie adaptera.
5. Każda decyzja i próba wykonania ma correlation ID; audit nie zawiera sekretów ani pełnych danych klienta bez uzasadnionej potrzeby.
6. Odtworzenie wdrożenia z dokumentacji i kopii zapasowej zostało wykonane w czystym środowisku.
7. Raport testowy podaje commit SHA, workflow run, wyniki, ograniczenia i znane ryzyka.

### Docelowe metryki techniczne (cele do walidacji)

- 100% objętych zakresem wywołań narzędzi ma decyzję przed wykonaniem;
- 0 niezatwierdzonych skutków ubocznych w zestawie testów negatywnych;
- P95 decyzji lokalnej poniżej 100 ms przy określonym profilu obciążenia;
- brak utraty zdarzeń audytowych w testach restartu i awarii;
- rozdzielenie danych i uprawnień między tenantami.

Cele nie są jeszcze zmierzonymi wynikami.

## 8. Pozycjonowanie i przewaga

Microsoft Agent 365 jest już ogólnodostępnym control plane dla obserwacji, zarządzania i zabezpieczania agentów. Nie należy konkurować hasłem „kolejny panel do wszystkich agentów”. Proponowane pozycjonowanie Vantage to lekka, niezależna od dostawcy warstwa egzekwowania polityki na poziomie konkretnego wywołania narzędzia, z prostą integracją dla zespołów budujących własnych agentów.

Przewaga musi zostać udowodniona testami: blokowanie przed skutkiem, action-bound approvals, jawne przyczyny decyzji, łatwe wdrożenie w prywatnym środowisku i brak zależności od jednego ekosystemu modeli.

## 9. Rynek i regulacje — czego używać w sprzedaży

- OWASP Agentic Applications 2026 opisuje Tool Misuse and Exploitation: agent może nadużyć legalnego narzędzia i doprowadzić do ujawnienia danych, manipulacji wynikiem lub przejęcia przepływu.
- NIST opublikował w maju 2026 analizę odpowiedzi dotyczących bezpieczeństwa agentów AI i wskazał, że obawy bezpieczeństwa są barierą wdrożeń.
- Microsoft Agent 365 jest ogólnodostępny od 1 maja 2026 — potwierdza, że kategoria governance/control plane jest aktywnym rynkiem.
- AI Act jest stosowany od 2 sierpnia 2026 z wyjątkami i wydłużonymi terminami dla części systemów wysokiego ryzyka. Vantage może pomagać tworzyć ślady kontroli, ale nie wolno twierdzić, że produkt zapewnia zgodność lub certyfikację AI Act.

Źródła:
- OWASP: https://genai.owasp.org/agentic-applications-2026/asi02-tool-misuse-and-exploitation/
- NIST: https://www.nist.gov/publications/summary-analysis-responses-request-information-regarding-security-considerations-ai
- Microsoft Agent 365: https://www.microsoft.com/en-us/security/blog/2026/05/01/microsoft-agent-365-now-generally-available-expands-capabilities-and-integrations/
- Komisja Europejska — AI Act: https://digital-strategy.ec.europa.eu/en/policies/regulatory-framework-ai

## 10. Model przychodów — hipotezy do sprawdzenia

### Pierwszy przychód: płatny pilot

Pilot ma być usługą ograniczoną do środowiska testowego klienta, jednego przepływu, maksymalnie dwóch agentów i pięciu narzędzi. Proponowany zakres cenowy do rozmów z klientami: **1 500–3 000 EUR netto** za analizę przepływu, konfigurację reguł, integrację testową, scenariusze negatywne i raport z wynikami.

To hipoteza cenowa, nie zaakceptowana oferta i nie cena gotowego produktu. Nie pobierać opłaty za „ochronę produkcji”, dopóki bramka wykonawcza nie przejdzie kryteriów akceptacji.

### Subskrypcja po zweryfikowanym MVP

| Pakiet (hipoteza) | Cena miesięczna | Proponowany limit |
|---|---:|---|
| Starter | 99 EUR | 3 agentów, 10 000 decyzji/mies. |
| Team | 299 EUR | 10 agentów, 50 000 decyzji/mies., approval queue i eksport audit |
| Business | 799 EUR | prywatne wdrożenie, role i dłuższa retencja |
| Enterprise | wycena indywidualna | SSO, SLA, integracje i wdrożenie w VPC |

Limity i ceny wymagają rozmów z klientami, pomiaru kosztu utrzymania i benchmarku konkurencji. Nie są cennikiem do publikacji.

## 11. Plan produktu

| Etap | Wynik | Warunek przejścia |
|---|---|---|
| M0 — product definition | brief, segment klienta, granice produktu, hipoteza ceny | ten dokument zatwierdzony wewnętrznie |
| M1 — policy core | schemat akcji, tenant/agent identity, reguły i fail-closed | testy kontraktu i negatywne |
| M2 — approvals + audit | kolejka człowieka i trwały dziennik | replay, expiry, tamper i tenant tests |
| M3 — SDK + adapter | przechwytywanie wywołań narzędzi przed efektem | testy bypass i end-to-end |
| M4 — cockpit + installer | interfejs, Docker, backup/restore, dokumentacja | czyste wdrożenie od zera |
| M5 — design partner pilot | płatny pilot w sandboxie klienta | raport z metrykami i akceptacja klienta |
| M6 — v1.0 | stabilne wydanie, licencja, support, cennik | przegląd bezpieczeństwa i release gate |

## 12. Decyzje otwarte przed publicznym launch

- wybór licencji lub modelu proprietary/commercial;
- analiza praw do nazwy Vantage i dostępności domeny/znaku;
- wybór pierwszego adaptera na podstawie klienta pilotażowego;
- polityka retencji, region danych i umowa powierzenia;
- poziom wsparcia, SLA i odpowiedzialność za integracje;
- oddzielenie AFE/Vantage Gate od osobnego projektu cyber-range również nazywanego Vantage.

**Wniosek:** pierwszy sprzedawalny produkt to nie cała AFE. To Vantage Gate — kontrola akcji agentów AI przed wykonaniem. Obecny stan pozwala rozpocząć budowę i rozmowy z partnerami projektowymi, ale nie uzasadnia jeszcze publicznej sprzedaży jako produkcyjnej ochrony.
