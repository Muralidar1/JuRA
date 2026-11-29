package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.Instrument;
import com.jura.jura_backend.entity.enums.InstrumentType;
import com.jura.jura_backend.entity.enums.LegalStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;
import java.util.UUID;

@Repository
public interface InstrumentRepository extends JpaRepository<Instrument, UUID> {

    Optional<Instrument> findByCode(String code);

    List<Instrument> findByInstrumentType(InstrumentType instrumentType);

    List<Instrument> findByLegalStatus(LegalStatus legalStatus);
}
