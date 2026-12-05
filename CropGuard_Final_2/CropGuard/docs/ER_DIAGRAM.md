# ER diagram (paste into https://mermaid.live to get a picture for your slides)

```mermaid
erDiagram
    companies ||--o{ plots : owns
    companies ||--o{ company_crops : needs
    crops ||--o{ company_crops : "is needed by"
    crops ||--o{ crop_requirements : "has ideal ranges"
    climate_zones ||--o{ locations : groups
    locations ||--o{ plots : "is located in"
    plots ||--o{ soil_tests : "has samples"
    soil_tests ||--o{ assessments : "is analysed in"
    crops ||--o{ assessments : "is checked in"
    assessments ||--o{ assessment_details : "has one row per value"
    amendments ||--o{ assessment_details : "is suggested in"

    companies { int id PK string name string industry }
    crops { int id PK string name }
    company_crops { int company_id FK int crop_id FK }
    crop_requirements { int id PK int crop_id FK string parameter double ideal_min double ideal_max double margin }
    amendments { int id PK string parameter string direction string name string type string advice }
    climate_zones { int id PK string name double temperature double humidity double rainfall string source }
    locations { int id PK string district int zone_id FK }
    plots { int id PK int company_id FK int location_id FK string name double area_acres }
    soil_tests { int id PK int plot_id FK double n double p double k double ph date tested_on }
    assessments { int id PK int soil_test_id FK int crop_id FK string verdict int score string climate_fit }
    assessment_details { int id PK int assessment_id FK string parameter double value string status int amendment_id FK }
```

Normalisation: ranges, fixes, districts and zones are stored once and referenced by id; a sample belongs to one plot,
a plot to one company; results are stored per sample, so history and trends are never lost.
