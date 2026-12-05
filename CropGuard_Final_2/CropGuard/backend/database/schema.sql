-- CropGuard database schema v2 (MySQL 8)
-- WARNING: this DROPS the old cropguard database and creates it again.
-- Run:  mysql -u root -p < database/schema.sql
DROP DATABASE IF EXISTS cropguard;
CREATE DATABASE cropguard CHARACTER SET utf8mb4;
USE cropguard;

-- Stakeholder: a food company (no login in this demo, chosen from a dropdown)
CREATE TABLE companies (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    name       VARCHAR(120) NOT NULL UNIQUE,
    industry   VARCHAR(80),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- The 22 crops the ML model knows
CREATE TABLE crops (
    id   INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(50) NOT NULL UNIQUE
);

-- Crops a company needs as raw material (many-to-many)
CREATE TABLE company_crops (
    company_id INT NOT NULL,
    crop_id    INT NOT NULL,
    PRIMARY KEY (company_id, crop_id),
    FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE CASCADE,
    FOREIGN KEY (crop_id)    REFERENCES crops(id)     ON DELETE CASCADE
);

-- Ideal range of each parameter for each crop (computed from the dataset by seed.py)
CREATE TABLE crop_requirements (
    id        INT AUTO_INCREMENT PRIMARY KEY,
    crop_id   INT NOT NULL,
    parameter ENUM('N','P','K','ph','temperature','humidity','rainfall') NOT NULL,
    ideal_min DOUBLE NOT NULL,
    ideal_max DOUBLE NOT NULL,
    margin    DOUBLE NOT NULL,      -- how far outside the ideal range still counts as "amber"
    UNIQUE (crop_id, parameter),
    FOREIGN KEY (crop_id) REFERENCES crops(id) ON DELETE CASCADE
);

-- Fixes for low / high values
CREATE TABLE amendments (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    parameter         ENUM('N','P','K','ph','temperature','humidity','rainfall') NOT NULL,
    direction         ENUM('low','high') NOT NULL,
    name              VARCHAR(80) NOT NULL,
    type              ENUM('organic','inorganic','practice') NOT NULL,
    advice            VARCHAR(255) NOT NULL
);

-- A group of nearby districts that share one typical climate (named after a major district)
CREATE TABLE climate_zones (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    name        VARCHAR(60) NOT NULL UNIQUE,
    latitude    DOUBLE NULL,
    longitude   DOUBLE NULL,
    temperature DOUBLE NULL,                         -- average, degrees C
    humidity    DOUBLE NULL,                         -- average relative humidity, %
    rainfall    DOUBLE NULL,                         -- average MONTHLY rainfall, mm
    source      ENUM('weather_api','manual','none') NOT NULL DEFAULT 'none',
    updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- Every district of Telangana points to one climate zone (one zone -> many districts)
CREATE TABLE locations (
    id       INT AUTO_INCREMENT PRIMARY KEY,
    district VARCHAR(60) NOT NULL UNIQUE,
    zone_id  INT NOT NULL,
    FOREIGN KEY (zone_id) REFERENCES climate_zones(id)
);

-- A candidate land of a company
CREATE TABLE plots (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    company_id  INT NOT NULL,
    location_id INT NOT NULL,
    name        VARCHAR(100) NOT NULL,
    area_acres  DOUBLE,
    notes       VARCHAR(255),
    farmer_name VARCHAR(100),                       -- the farmer / supplier who owns the land
    contract_status ENUM('none','shortlisted','contracted','rejected') NOT NULL DEFAULT 'none',
    image_url   VARCHAR(255),
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (company_id)  REFERENCES companies(id) ON DELETE CASCADE,
    FOREIGN KEY (location_id) REFERENCES locations(id)
);

-- One soil sample of a plot. Soil values are required; climate values are OPTIONAL overrides.
CREATE TABLE soil_tests (
    id          INT AUTO_INCREMENT PRIMARY KEY,
    plot_id     INT NOT NULL,
    n           DOUBLE NULL,
    p           DOUBLE NULL,
    k           DOUBLE NULL,
    ph          DOUBLE NULL CHECK (ph IS NULL OR ph BETWEEN 0 AND 14),
    temperature DOUBLE NULL,
    humidity    DOUBLE NULL CHECK (humidity IS NULL OR humidity BETWEEN 0 AND 100),
    rainfall    DOUBLE NULL CHECK (rainfall IS NULL OR rainfall >= 0),
    tested_on   DATE NOT NULL,
    FOREIGN KEY (plot_id) REFERENCES plots(id) ON DELETE CASCADE
);

-- Result of analysing one crop on one soil sample
CREATE TABLE assessments (
    id             INT AUTO_INCREMENT PRIMARY KEY,
    soil_test_id   INT NOT NULL,
    crop_id        INT NOT NULL,
    verdict        ENUM('suitable','borderline','not_suitable','incomplete') NOT NULL,
    score          INT NOT NULL,
    climate_fit    ENUM('good','fair','poor','not_checked') NOT NULL,
    climate_source ENUM('manual','zone','none') NOT NULL,
    ml_probability DOUBLE NULL,
    ml_source      VARCHAR(10) NULL,
    created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (soil_test_id) REFERENCES soil_tests(id) ON DELETE CASCADE,
    FOREIGN KEY (crop_id)      REFERENCES crops(id)
);

-- Per-parameter result inside an assessment
CREATE TABLE assessment_details (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    assessment_id INT NOT NULL,
    parameter     ENUM('N','P','K','ph','temperature','humidity','rainfall') NOT NULL,
    value         DOUBLE NULL,
    status        ENUM('green','amber','red','missing') NOT NULL,
    ideal_min     DOUBLE NOT NULL,
    ideal_max     DOUBLE NOT NULL,
    amendment_id  INT NULL,
    FOREIGN KEY (assessment_id) REFERENCES assessments(id) ON DELETE CASCADE,
    FOREIGN KEY (amendment_id)  REFERENCES amendments(id)
);

CREATE INDEX idx_plots_company ON plots(company_id);
CREATE INDEX idx_tests_plot    ON soil_tests(plot_id);
CREATE INDEX idx_assess_test   ON assessments(soil_test_id);
