use crate::{cache::MySqlTableMetaReader, DbError};
use bigdecimal::BigDecimal;
use seata_at::{MySqlDmlSelection, SqlRecognizer, SqlType};
use seata_datasource::{
    ColumnMeta, ColumnType, DecimalValue, Field, FieldValue, ImageError, MySqlType,
    Row as ImageRow, TableMeta, TableRecords,
};
use sqlx::{
    mysql::{MySqlArguments, MySqlRow},
    Arguments, MySql, Row, Transaction, TypeInfo, ValueRef,
};
use std::{collections::HashMap, str::FromStr};

/// 同事务长度预检、锁定与精确行构造；不执行业务SQL。
/// 对应 Java: org.apache.seata.rm.datasource.sql.struct.TableRecords#buildRecords的MySQL读取路径（部分实现）。
pub(crate) struct MySqlImageReader;
impl MySqlImageReader {
    /// 参数为正式识别结果和完整原参数；返回本地形状/预算校验，不访问数据库。
    pub(crate) fn validate_request(
        sql: &SqlRecognizer,
        parameters: &[FieldValue],
    ) -> Result<(), DbError> {
        if sql.sql_type() == SqlType::Insert {
            return Err(DbError::Unsupported {
                feature: "INSERT before image path not implemented",
            });
        }
        Self::validate_parameters(sql, parameters)
    }
    /// 参数为已验证SQL和完整原绑定；返回单元/总量预算检查，供只执行一次的DML共用。
    pub(crate) fn validate_parameters(
        sql: &SqlRecognizer,
        parameters: &[FieldValue],
    ) -> Result<(), DbError> {
        if parameters.len() != sql.parameter_count()
            || sql.predicate_parameter_start() > parameters.len()
        {
            return Err(DbError::Input {
                reason: "exact original parameter count required",
            });
        }
        if let Some(selection) = sql.dml_selection() {
            selection
                .limit_value(parameters)
                .map_err(|_| DbError::Input {
                    reason: "DML LIMIT requires an original integer within 0..1024",
                })?;
        }
        let mut total = 0usize;
        for value in parameters {
            let bytes = value.value_bytes();
            total = total.checked_add(bytes).ok_or(ImageError::Budget {
                limit: "parameter bytes overflow",
            })?;
            if bytes > 1_048_576 || total > 8_388_608 {
                return Err(ImageError::Budget {
                    limit: "parameter payload",
                }
                .into());
            }
        }
        Ok(())
    }
    /// 参数为原拥有式事务、schema、识别结果及原参数；返回持锁完整前镜像，任何失败不发布部分结果。
    pub(crate) async fn read(
        tx: &mut Transaction<'static, MySql>,
        database: &str,
        sql: &SqlRecognizer,
        parameters: &[FieldValue],
    ) -> Result<TableRecords, DbError> {
        let table = MySqlTableMetaReader::fetch(tx, database, sql.table_name()).await?;
        Self::validate_columns(&table, sql)?;
        let predicate_parameters = &parameters[sql.predicate_parameter_start()..];
        Self::read_locked_with_alias(
            tx,
            &table,
            sql.predicate_sql(),
            predicate_parameters,
            sql.table_alias(),
            sql.dml_selection(),
        )
        .await
    }
    /// 参数为同事务MDL下的完整表、受控条件与原生绑定；返回经过长度预算预检的全列镜像。
    pub(crate) async fn read_locked(
        tx: &mut Transaction<'static, MySql>,
        table: &TableMeta,
        predicate: Option<&str>,
        parameters: &[FieldValue],
    ) -> Result<TableRecords, DbError> {
        Self::read_locked_with_alias(tx, table, predicate, parameters, None, None).await
    }
    async fn read_locked_with_alias(
        tx: &mut Transaction<'static, MySql>,
        table: &TableMeta,
        predicate: Option<&str>,
        parameters: &[FieldValue],
        alias: Option<&str>,
        selection: Option<&MySqlDmlSelection>,
    ) -> Result<TableRecords, DbError> {
        let suffix = Self::suffix(table, predicate, alias, selection)?;
        let quoted = table
            .columns()
            .iter()
            .map(|column| TableMeta::quote_identifier(column.name()))
            .collect::<Result<Vec<_>, _>>()?;
        let lengths = table
            .columns()
            .iter()
            .zip(&quoted)
            .map(|(column, name)| Self::length_projection(column, name))
            .collect::<Vec<_>>()
            .join(", ");
        // 只取长度与NULL标记，避免先把超限BLOB交给驱动分配；RR锁覆盖下一次同条件读取。
        let preflight_sql = format!("SELECT {lengths}{suffix}");
        Self::sql_budget(&preflight_sql)?;
        let preflight = sqlx::query_with(&preflight_sql, Self::arguments(parameters)?)
            .fetch_all(&mut **tx)
            .await
            .map_err(|e| DbError::driver("image length preflight", e))?;
        let sizes = Self::preflight_sizes(&preflight, table.columns().len())?;
        let mut records = TableRecords::new(table.clone());
        if sizes.is_empty() {
            return Ok(records);
        }
        let projected = table
            .columns()
            .iter()
            .zip(&quoted)
            .map(|(c, q)| Self::projection(c, q))
            .collect::<Vec<_>>();
        let values_sql = format!("SELECT {}{suffix}", projected.join(", "));
        Self::sql_budget(&values_sql)?;
        let values = sqlx::query_with(&values_sql, Self::arguments(parameters)?)
            .fetch_all(&mut **tx)
            .await
            .map_err(|e| DbError::driver("image values", e))?;
        if values.len() != sizes.len() {
            return Err(DbError::Input {
                reason: "locked image row count changed",
            });
        }
        for (row, lengths) in values.iter().zip(sizes) {
            let mut fields = Vec::with_capacity(table.columns().len());
            for (index, column) in table.columns().iter().enumerate() {
                let value = Self::decode(row, index, column)?;
                let actual = if matches!(value, FieldValue::Null) {
                    None
                } else {
                    Some(value.value_bytes() as u64)
                };
                if actual != lengths[index] {
                    return Err(DbError::Input {
                        reason: "locked image length/null marker changed",
                    });
                }
                fields.push(Field::new(column, value)?);
            }
            records.add(ImageRow::new(table, fields)?)?;
        }
        Ok(records)
    }
    fn validate_columns(table: &TableMeta, sql: &SqlRecognizer) -> Result<(), DbError> {
        if let Some(selection) = sql.dml_selection() {
            selection
                .validate_table(table)
                .map_err(|_| DbError::Unsupported {
                    feature:
                        "DML order requires existing columns and complete primary key when limited",
                })?;
        }
        if table.columns().iter().any(|c| c.domain().is_none()) {
            return Err(DbError::Unsupported {
                feature: "physical column domains required",
            });
        }
        if sql.sql_type() == SqlType::Update {
            for name in sql.columns() {
                let column = table.column(name).ok_or(DbError::Input {
                    reason: "unknown assignment column",
                })?;
                if column.primary_key_ordinal().is_some() {
                    return Err(DbError::Unsupported {
                        feature: "primary key update",
                    });
                }
            }
        }
        Ok(())
    }
    fn suffix(
        table: &TableMeta,
        predicate: Option<&str>,
        alias: Option<&str>,
        selection: Option<&MySqlDmlSelection>,
    ) -> Result<String, DbError> {
        if predicate.is_some_and(|value| value.len() > 1_048_576) {
            return Err(ImageError::Budget {
                limit: "generated SQL",
            }
            .into());
        }
        let predicate = predicate.map_or_else(String::new, |p| format!(" WHERE {p}"));
        let alias = alias
            .map(|name| TableMeta::quote_identifier(name).map(|name| format!(" AS {name}")))
            .transpose()?
            .unwrap_or_default();
        let keys = table
            .primary_key_columns()
            .map(|column| TableMeta::quote_identifier(column.name()))
            .collect::<Result<Vec<_>, _>>()?
            .join(", ");
        let selection = selection.map_or_else(
            || format!("ORDER BY {keys} LIMIT 1025"),
            MySqlDmlSelection::suffix_sql,
        );
        Ok(format!(
            " FROM {}{alias}{predicate} {selection} FOR UPDATE",
            TableMeta::quote_identifier(table.name())?
        ))
    }
    /// 参数为有限原生值；返回SQLx编码参数，不把DECIMAL降为字符串类型。
    pub(crate) fn arguments(parameters: &[FieldValue]) -> Result<MySqlArguments, DbError> {
        let mut arguments = MySqlArguments::default();
        for value in parameters {
            let result = match value {
                FieldValue::LocalDate(v) => arguments.add(v.to_sql_string()),
                FieldValue::InternalTime(v) => arguments.add(v.to_sql_string(6)?),
                FieldValue::Timestamp(v) => arguments.add(v.to_sql_utc_string()),
                FieldValue::LocalDateTime(v) => arguments.add(v.to_sql_string()),
                FieldValue::Null => arguments.add(Option::<i64>::None),
                FieldValue::Signed(v) => arguments.add(*v),
                FieldValue::Unsigned(v) => arguments.add(*v),
                FieldValue::Text(v) => arguments.add(v.as_str()),
                FieldValue::Binary(v) => arguments.add(v.as_slice()),
                FieldValue::Decimal(v) => arguments.add(BigDecimal::from_str(v.as_str()).map_err(
                    |_| DbError::Input {
                        reason: "exact decimal parameter",
                    },
                )?),
            };
            result.map_err(|_| DbError::Input {
                reason: "parameter encoding",
            })?;
        }
        Ok(arguments)
    }
    /// 参数为已认证物理列和安全引用名；返回无原值分配的长度/NULL 预检投影。
    pub(crate) fn length_projection(column: &ColumnMeta, name: &str) -> String {
        let expression = match column.kind() {
            ColumnType::LocalDate => {
                format!("CASE WHEN {name} IS NULL THEN NULL ELSE 10 END")
            }
            ColumnType::InternalTime => {
                format!("CASE WHEN {name} IS NULL THEN NULL ELSE 17 END")
            }
            ColumnType::Timestamp | ColumnType::LocalDateTime => {
                format!("CASE WHEN {name} IS NULL THEN NULL ELSE 26 END")
            }
            ColumnType::SignedInteger | ColumnType::UnsignedInteger => {
                format!("CASE WHEN {name} IS NULL THEN NULL ELSE 8 END")
            }
            ColumnType::Decimal => {
                format!("OCTET_LENGTH(CAST({name} AS CHAR CHARACTER SET utf8mb4))")
            }
            ColumnType::Text | ColumnType::Binary => format!("OCTET_LENGTH({name})"),
        };
        format!("CAST({expression} AS UNSIGNED)")
    }
    pub(crate) fn preflight_sizes(
        rows: &[MySqlRow],
        columns: usize,
    ) -> Result<Vec<Vec<Option<u64>>>, DbError> {
        if rows.len() > 1024 {
            return Err(ImageError::Budget {
                limit: "1024 image rows",
            }
            .into());
        }
        let mut total = 0u64;
        let mut sizes = Vec::with_capacity(rows.len());
        for row in rows {
            let mut lengths = Vec::with_capacity(columns);
            for index in 0..columns {
                let length: Option<u64> = row
                    .try_get(index)
                    .map_err(|e| DbError::driver("image length decode", e))?;
                let bytes = length.unwrap_or(0);
                total = total.checked_add(bytes).ok_or(ImageError::Budget {
                    limit: "image bytes overflow",
                })?;
                if bytes > 1_048_576 || total > 8_388_608 {
                    return Err(ImageError::Budget {
                        limit: "image field/total payload",
                    }
                    .into());
                }
                lengths.push(length);
            }
            sizes.push(lengths);
        }
        Ok(sizes)
    }
    /// 参数为原数据库行/位置及真实列；返回精确且保留NULL的值，未复制服务器错误文本。
    pub(crate) fn decode(
        row: &MySqlRow,
        index: usize,
        column: &ColumnMeta,
    ) -> Result<FieldValue, DbError> {
        let raw = row
            .try_get_raw(index)
            .map_err(|e| DbError::driver("image NULL marker", e))?;
        let json = column.mysql_type() == Some(MySqlType::Json);
        if json && raw.type_info().name() != "JSON" {
            return Err(DbError::Unsupported {
                feature: "JSON image native type differs",
            });
        }
        if matches!(
            column.kind(),
            ColumnType::Timestamp
                | ColumnType::LocalDateTime
                | ColumnType::LocalDate
                | ColumnType::InternalTime
        ) && raw.type_info().name() != "VARCHAR"
        {
            return Err(DbError::Unsupported {
                feature: "temporal value requires the bounded calendar projection",
            });
        }
        if raw.is_null() {
            return Ok(FieldValue::Null);
        }
        match column.kind() {
            ColumnType::Timestamp
            | ColumnType::LocalDateTime
            | ColumnType::LocalDate
            | ColumnType::InternalTime => {
                let bytes: &[u8] = row
                    .try_get(index)
                    .map_err(|e| DbError::driver("temporal projected text", e))?;
                let text = std::str::from_utf8(bytes).map_err(|_| DbError::Input {
                    reason: "temporal text encoding",
                })?;
                if column.kind() == ColumnType::LocalDate {
                    Ok(FieldValue::LocalDate(
                        seata_datasource::LocalDate::parse_sql(text)?,
                    ))
                } else if column.kind() == ColumnType::InternalTime {
                    Ok(FieldValue::InternalTime(
                        seata_datasource::InternalTime::parse_sql(text)?,
                    ))
                } else if column.kind() == ColumnType::Timestamp {
                    Ok(FieldValue::Timestamp(
                        seata_datasource::Timestamp::parse_sql_utc(text)?,
                    ))
                } else {
                    Ok(FieldValue::LocalDateTime(
                        seata_datasource::LocalDateTime::parse_sql(text)?,
                    ))
                }
            }
            ColumnType::SignedInteger => row
                .try_get(index)
                .map(FieldValue::Signed)
                .map_err(|e| DbError::driver("signed image", e)),
            ColumnType::UnsignedInteger => row
                .try_get(index)
                .map(FieldValue::Unsigned)
                .map_err(|e| DbError::driver("unsigned image", e)),
            ColumnType::Text => {
                // 物理元数据已经确认文本及字符集；MySQL 的二进制排序标记不能代替列类型。
                // SQLx 0.8.6 的 bytes 兼容表不含 JSON；仅在上方核对原生 JSON 后取其文本字节。
                // 不使用 SQLx Json<Value>，避免对服务器 JSON 中的数值进行二次解析。
                let bytes: &[u8] = if json {
                    row.try_get_unchecked(index)
                } else {
                    row.try_get(index)
                }
                .map_err(|e| DbError::driver("text image", e))?;
                let text = std::str::from_utf8(bytes).map_err(|error| {
                    DbError::driver("text image", sqlx::Error::Decode(Box::new(error)))
                })?;
                Ok(FieldValue::Text(text.to_owned()))
            }
            ColumnType::Binary => row
                .try_get(index)
                .map(FieldValue::Binary)
                .map_err(|e| DbError::driver("binary image", e)),
            ColumnType::Decimal => {
                let value: BigDecimal = row
                    .try_get(index)
                    .map_err(|e| DbError::driver("decimal image", e))?;
                Ok(FieldValue::Decimal(DecimalValue::new(
                    &value.to_plain_string(),
                )?))
            }
        }
    }
    /// 参数为原列元数据和已验证带引号标识符；返回有界日历投影或原标识符。
    pub(crate) fn projection(column: &ColumnMeta, quoted: &str) -> String {
        // 原事务已经持有 MDL 并复核 DATETIME/TIMESTAMP 物理定义；显式日历投影避免零日期被 SQLx 变成 NULL。
        if matches!(
            column.kind(),
            ColumnType::Timestamp
                | ColumnType::LocalDateTime
                | ColumnType::LocalDate
                | ColumnType::InternalTime
        ) {
            format!("CAST({quoted} AS CHAR CHARACTER SET utf8mb4)")
        } else {
            quoted.to_owned()
        }
    }
    /// 参数为内部生成SQL；超过1MiB时在发送前明确拒绝。
    pub(crate) fn sql_budget(sql: &str) -> Result<(), DbError> {
        if sql.len() > 1_048_576 {
            Err(ImageError::Budget {
                limit: "1MiB generated SQL",
            }
            .into())
        } else {
            Ok(())
        }
    }
    /// 参数为完整镜像；返回索引顺序的原PK值，每个字段保持精确类型。
    pub(crate) fn primary_values(records: &TableRecords) -> Result<Vec<Vec<FieldValue>>, DbError> {
        let keys: Vec<Vec<_>> = records
            .rows()
            .iter()
            .map(|row| {
                row.primary_keys()
                    .map(|field| field.value().clone())
                    .collect()
            })
            .collect();
        Self::validate_keys(records.table_meta(), &keys)?;
        Ok(keys)
    }
    /// 参数为真实表与原PK元组；在一次全序查询内取镜像，不复用可能变化的业务WHERE。
    pub(crate) async fn read_keys(
        tx: &mut Transaction<'static, MySql>,
        table: &TableMeta,
        keys: &[Vec<FieldValue>],
    ) -> Result<TableRecords, DbError> {
        Self::validate_keys(table, keys)?;
        if keys.is_empty() {
            return Ok(TableRecords::new(table.clone()));
        }
        let names = table
            .primary_key_columns()
            .map(|c| TableMeta::quote_identifier(c.name()))
            .collect::<Result<Vec<_>, _>>()?;
        let tuple = format!(
            "({})",
            names
                .iter()
                .map(|name| format!("{name} = ?"))
                .collect::<Vec<_>>()
                .join(" AND ")
        );
        let predicate = vec![tuple; keys.len()].join(" OR ");
        let values: Vec<_> = keys.iter().flat_map(|key| key.iter().cloned()).collect();
        Self::read_locked(tx, table, Some(&predicate), &values).await
    }
    /// 参数为原选中主键序列；读取同一集合后仅按原身份重排，不重新计算原 WHERE/ORDER。
    /// 对应 Java: UpdateExecutor#afterImage 的原主键定位；保持 Rust Undo 成对身份序约束。
    pub(crate) async fn read_keys_in_original_order(
        tx: &mut Transaction<'static, MySql>,
        table: &TableMeta,
        keys: &[Vec<FieldValue>],
    ) -> Result<TableRecords, DbError> {
        let records = Self::read_keys(tx, table, keys).await?;
        let mut rows: HashMap<Vec<FieldValue>, &ImageRow> = records
            .rows()
            .iter()
            .map(|row| {
                (
                    row.primary_keys()
                        .map(|field| field.value().clone())
                        .collect(),
                    row,
                )
            })
            .collect();
        if rows.len() != records.rows().len() || rows.len() != keys.len() {
            return Err(ImageError::Invalid {
                reason: "selected DML after image identity set changed",
            }
            .into());
        }
        let mut ordered = TableRecords::new(table.clone());
        for key in keys {
            let row = rows.remove(key).ok_or(ImageError::Invalid {
                reason: "selected DML after image identity missing",
            })?;
            ordered.add(row.clone())?;
        }
        Ok(ordered)
    }
    fn validate_keys(table: &TableMeta, keys: &[Vec<FieldValue>]) -> Result<(), DbError> {
        let columns: Vec<_> = table.primary_key_columns().collect();
        if keys.len() > 1024
            || keys
                .len()
                .checked_mul(columns.len())
                .is_none_or(|cells| cells > 8192)
        {
            return Err(ImageError::Budget {
                limit: "1024 key rows/8192 key cells",
            }
            .into());
        }
        let mut total = 0usize;
        for key in keys {
            if key.len() != columns.len() {
                return Err(DbError::Input {
                    reason: "complete primary tuple required",
                });
            }
            for (value, column) in key.iter().zip(&columns) {
                total = total
                    .checked_add(value.value_bytes())
                    .ok_or(ImageError::Budget {
                        limit: "key payload overflow",
                    })?;
                if value.value_bytes() > 1_048_576 || total > 8_388_608 {
                    return Err(ImageError::Budget {
                        limit: "key payload",
                    }
                    .into());
                }
                Field::new(column, value.clone())?;
            }
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    #![allow(clippy::unwrap_used)]
    use super::MySqlImageReader;
    use crate::DbError;
    use seata_at::SqlRecognizerFactory;
    use seata_datasource::{FieldValue, ImageError};

    #[tokio::test]
    async fn json_wire_type_is_checked_before_unchecked_bytes_or_null() {
        use crate::mysql_loopback_fixture::{authenticate, read_command, write_packet};
        use seata_datasource::{ColumnDomain, ColumnMeta, ColumnType, MySqlType};
        use sqlx::{Connection, MySqlConnection};
        use tokio::net::TcpListener;
        tokio::time::timeout(std::time::Duration::from_secs(5), async {
            let column = ColumnMeta::new(
                "v".into(),
                ColumnType::Text,
                true,
                1,
                None,
                None,
                None,
                None,
            )
            .unwrap()
            .with_domain(ColumnDomain::Json)
            .unwrap()
            .with_mysql_type(MySqlType::Json)
            .unwrap();
            for (kind, value) in [
                (245, Some(b"null".to_vec())),
                (245, None),
                (253, Some(b"null".to_vec())),
                (253, None),
                (245, Some(vec![255])),
            ] {
                let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
                let address = listener.local_addr().unwrap();
                let server_value = value.clone();
                let server = tokio::spawn(async move {
                    let (mut socket, _) = listener.accept().await.unwrap();
                    authenticate(&mut socket, 42).await.unwrap();
                    assert_eq!(
                        read_command(&mut socket).await.unwrap().unwrap(),
                        b"\x03SELECT v"
                    );
                    write_packet(&mut socket, 1, &[1]).await.unwrap();
                    let mut meta = Vec::new();
                    for name in ["def", "", "json_work", "json_work", "v", "v"] {
                        meta.push(name.len() as u8);
                        meta.extend_from_slice(name.as_bytes());
                    }
                    meta.extend_from_slice(&[12, 45, 0, 0, 4, 0, 0, kind, 0, 0, 0, 0, 0]);
                    write_packet(&mut socket, 2, &meta).await.unwrap();
                    write_packet(&mut socket, 3, &[254, 0, 0, 2, 0])
                        .await
                        .unwrap();
                    let row = if let Some(bytes) = server_value {
                        let mut row = vec![bytes.len() as u8];
                        row.extend(bytes);
                        row
                    } else {
                        vec![251]
                    };
                    write_packet(&mut socket, 4, &row).await.unwrap();
                    write_packet(&mut socket, 5, &[254, 0, 0, 2, 0])
                        .await
                        .unwrap();
                });
                let options = sqlx::mysql::MySqlConnectOptions::new()
                    .host("127.0.0.1")
                    .port(address.port())
                    .username("fixture")
                    .ssl_mode(sqlx::mysql::MySqlSslMode::Disabled);
                let mut connection = MySqlConnection::connect_with(&options).await.unwrap();
                let row = sqlx::raw_sql("SELECT v")
                    .fetch_one(&mut connection)
                    .await
                    .unwrap();
                let result = MySqlImageReader::decode(&row, 0, &column);
                if kind != 245 {
                    assert!(matches!(
                        result,
                        Err(DbError::Unsupported {
                            feature: "JSON image native type differs"
                        })
                    ));
                } else if value.as_deref() == Some(&[255]) {
                    assert!(matches!(result, Err(DbError::Driver { .. })));
                } else {
                    assert_eq!(
                        result.unwrap(),
                        if value.is_none() {
                            FieldValue::Null
                        } else {
                            FieldValue::Text("null".into())
                        }
                    );
                }
                drop(connection);
                server.await.unwrap();
            }
        })
        .await
        .unwrap();
    }

    #[test]
    fn oversized_parameters_are_rejected_before_native_argument_encoding() {
        let one = SqlRecognizerFactory::recognize("DELETE FROM account WHERE a=?").unwrap();
        assert!(matches!(
            MySqlImageReader::validate_request(&one, &[]),
            Err(DbError::Input { .. })
        ));
        assert!(matches!(
            MySqlImageReader::validate_request(&one, &[FieldValue::Binary(vec![0; 1_048_577])]),
            Err(DbError::Image(ImageError::Budget { .. }))
        ));
        let many =
            SqlRecognizerFactory::recognize("DELETE FROM account WHERE a IN (?,?,?,?,?,?,?,?,?)")
                .unwrap();
        let parameters = vec![FieldValue::Binary(vec![0; 1_000_000]); 9];
        assert!(matches!(
            MySqlImageReader::validate_request(&many, &parameters),
            Err(DbError::Image(ImageError::Budget { .. }))
        ));
        assert!(
            MySqlImageReader::validate_request(&one, &[FieldValue::Unsigned(u64::MAX)]).is_ok()
        );
    }
}
