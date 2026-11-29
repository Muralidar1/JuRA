package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.LegalQuery;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.UUID;

@Repository
public interface LegalQueryRepository extends JpaRepository<LegalQuery, UUID> {

    List<LegalQuery> findAllByUserEmailOrderByCreatedAtDesc(String email);
}
