
-- Create database
CREATE DATABASE IF NOT EXISTS BucketList;
USE BucketList;

-- Users table
CREATE TABLE IF NOT EXISTS tbl_user (
    user_id BIGINT NOT NULL AUTO_INCREMENT,
    user_name VARCHAR(100),
    user_username VARCHAR(100),
    user_password VARCHAR(255),
    PRIMARY KEY (user_id),
    UNIQUE KEY unique_username (user_username)
);

-- Sample user
INSERT INTO tbl_user (user_id, user_name, user_username, user_password)
VALUES (10, 'ahmed', 'ahmed', 'ahmed');

-- Signup procedure
DROP PROCEDURE IF EXISTS sp_createUser;

DELIMITER //

CREATE PROCEDURE sp_createUser(
    IN p_name VARCHAR(100),
    IN p_username VARCHAR(100),
    IN p_password VARCHAR(255)
)
BEGIN
    IF EXISTS (
        SELECT 1 FROM tbl_user
        WHERE user_username = p_username
    ) THEN
        SELECT 'Username Exists !!';
    ELSE
        INSERT INTO tbl_user (
            user_name,
            user_username,
            user_password
        )
        VALUES (
            p_name,
            p_username,
            p_password
        );
    END IF;
END //

DELIMITER ;

-- Login procedure
DROP PROCEDURE IF EXISTS sp_validateLogin;

DELIMITER //

CREATE PROCEDURE sp_validateLogin(
    IN p_username VARCHAR(100)
)
BEGIN
    SELECT * FROM tbl_user
    WHERE user_username = p_username;
END //

DELIMITER ;

-- Wishes table
CREATE TABLE IF NOT EXISTS tbl_wish (
    wish_id INT NOT NULL AUTO_INCREMENT,
    wish_title VARCHAR(45),
    wish_description VARCHAR(5000),
    wish_user_id BIGINT,
    wish_date DATETIME,
    PRIMARY KEY (wish_id),
    FOREIGN KEY (wish_user_id) REFERENCES tbl_user(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Add wish procedure
DROP PROCEDURE IF EXISTS sp_addWish;

DELIMITER //

CREATE PROCEDURE sp_addWish(
    IN p_title VARCHAR(45),
    IN p_description VARCHAR(5000),
    IN p_user_id BIGINT
)
BEGIN
    INSERT INTO tbl_wish (
        wish_title,
        wish_description,
        wish_user_id,
        wish_date
    )
    VALUES (
        p_title,
        p_description,
        p_user_id,
        NOW()
    );
END //

DELIMITER ;

-- Get wishes procedure
DROP PROCEDURE IF EXISTS sp_GetWishByUser;

DELIMITER //

CREATE PROCEDURE sp_GetWishByUser(
    IN p_user_id BIGINT
)
BEGIN
    SELECT * FROM tbl_wish
    WHERE wish_user_id = p_user_id;
END //

DELIMITER ;
