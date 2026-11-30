package com.jura.jura_backend.repository;

import com.jura.jura_backend.entity.DateRule;
import com.jura.jura_backend.entity.enums.DateRuleType;
import com.jura.jura_backend.entity.enums.TemporalRuleReviewStatus;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.UUID;

@Repository
public interface DateRuleRepository extends JpaRepository<DateRule, UUID> {

    List<DateRule> findByInstrumentId(UUID instrumentId);

    List<DateRule> findByProvisionId(UUID provisionId);

    List<DateRule> findByProvisionVersionId(UUID provisionVersionId);

    List<DateRule> findByRuleType(DateRuleType ruleType);

    List<DateRule> findByReviewStatus(TemporalRuleReviewStatus reviewStatus);
}
