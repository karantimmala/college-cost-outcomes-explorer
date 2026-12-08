CREATE DATABASE IF NOT EXISTS college_explorer
  CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE college_explorer;

CREATE TABLE IF NOT EXISTS import_batches (
    batch_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    source_name VARCHAR(100) NOT NULL,
    source_url VARCHAR(500) NULL,
    release_label VARCHAR(100) NOT NULL,
    source_sha256 CHAR(64) NOT NULL,
    started_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at DATETIME NULL,
    status ENUM('STARTED', 'COMPLETED', 'FAILED') NOT NULL DEFAULT 'STARTED',
    accepted_rows INT NOT NULL DEFAULT 0,
    rejected_rows INT NOT NULL DEFAULT 0,
    notes VARCHAR(500) NULL,
    UNIQUE KEY uq_import_source_hash (source_name, source_sha256)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS program_groups (
    opeid6 CHAR(6) PRIMARY KEY,
    group_name VARCHAR(255) NOT NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS institutions (
    unitid CHAR(8) PRIMARY KEY,
    opeid6 CHAR(6) NOT NULL,
    institution_name VARCHAR(255) NOT NULL,
    city VARCHAR(100) NULL,
    state CHAR(2) NOT NULL,
    latitude DECIMAL(9,6) NULL,
    longitude DECIMAL(9,6) NULL,
    main_campus BOOLEAN NULL,
    CONSTRAINT fk_institution_group FOREIGN KEY (opeid6)
        REFERENCES program_groups (opeid6),
    INDEX idx_institutions_state (state),
    INDEX idx_institutions_opeid6 (opeid6)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS institution_years (
    unitid CHAR(8) NOT NULL,
    data_year SMALLINT NOT NULL,
    control_code TINYINT NOT NULL,
    control_name VARCHAR(30) NOT NULL,
    predominant_degree_code TINYINT NULL,
    student_size INT NULL,
    pell_share DECIMAL(7,6) NULL,
    admission_rate DECIMAL(7,6) NULL,
    completion_rate DECIMAL(7,6) NULL,
    import_batch_id BIGINT NOT NULL,
    PRIMARY KEY (unitid, data_year),
    CONSTRAINT fk_year_institution FOREIGN KEY (unitid)
        REFERENCES institutions (unitid),
    CONSTRAINT fk_year_batch FOREIGN KEY (import_batch_id)
        REFERENCES import_batches (batch_id),
    CONSTRAINT chk_pell_share CHECK (pell_share IS NULL OR pell_share BETWEEN 0 AND 1),
    CONSTRAINT chk_admission_rate CHECK (admission_rate IS NULL OR admission_rate BETWEEN 0 AND 1),
    CONSTRAINT chk_completion_rate CHECK (completion_rate IS NULL OR completion_rate BETWEEN 0 AND 1),
    INDEX idx_year_data_year (data_year),
    INDEX idx_year_control (control_name)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS net_prices (
    unitid CHAR(8) NOT NULL,
    data_year SMALLINT NOT NULL,
    income_band VARCHAR(20) NOT NULL,
    band_order TINYINT NOT NULL,
    net_price DECIMAL(12,2) NULL,
    price_basis ENUM('PUBLIC', 'PRIVATE') NOT NULL,
    source_metric_code VARCHAR(100) NOT NULL,
    missingness_code VARCHAR(40) NOT NULL,
    PRIMARY KEY (unitid, data_year, income_band),
    CONSTRAINT fk_price_year FOREIGN KEY (unitid, data_year)
        REFERENCES institution_years (unitid, data_year),
    CONSTRAINT chk_net_price CHECK (net_price IS NULL OR net_price >= 0),
    INDEX idx_price_year_band_price (data_year, income_band, net_price)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS fields_of_study (
    cip4 CHAR(4) NOT NULL,
    credential_level TINYINT NOT NULL,
    cip_description VARCHAR(255) NOT NULL,
    credential_name VARCHAR(100) NOT NULL,
    PRIMARY KEY (cip4, credential_level),
    INDEX idx_field_description (cip_description)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS institution_offerings (
    unitid CHAR(8) NOT NULL,
    cip4 CHAR(4) NOT NULL,
    credential_level TINYINT NOT NULL,
    completers_count INT NULL,
    PRIMARY KEY (unitid, cip4, credential_level),
    CONSTRAINT fk_offering_institution FOREIGN KEY (unitid)
        REFERENCES institutions (unitid),
    CONSTRAINT fk_offering_field FOREIGN KEY (cip4, credential_level)
        REFERENCES fields_of_study (cip4, credential_level),
    CONSTRAINT chk_completers CHECK (completers_count IS NULL OR completers_count >= 0),
    INDEX idx_offering_field (cip4, credential_level, unitid)
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS program_outcomes (
    opeid6 CHAR(6) NOT NULL,
    cip4 CHAR(4) NOT NULL,
    credential_level TINYINT NOT NULL,
    cohort VARCHAR(40) NOT NULL,
    outcome_year SMALLINT NOT NULL,
    median_debt DECIMAL(12,2) NULL,
    median_earnings DECIMAL(12,2) NULL,
    missingness_code VARCHAR(40) NOT NULL,
    PRIMARY KEY (opeid6, cip4, credential_level, cohort),
    CONSTRAINT fk_outcome_group FOREIGN KEY (opeid6)
        REFERENCES program_groups (opeid6),
    CONSTRAINT fk_outcome_field FOREIGN KEY (cip4, credential_level)
        REFERENCES fields_of_study (cip4, credential_level),
    CONSTRAINT chk_median_debt CHECK (median_debt IS NULL OR median_debt >= 0),
    CONSTRAINT chk_median_earnings CHECK (median_earnings IS NULL OR median_earnings >= 0),
    INDEX idx_outcome_field (cip4, credential_level, median_earnings),
    INDEX idx_outcome_group (opeid6, cip4, credential_level)
) ENGINE=InnoDB;

