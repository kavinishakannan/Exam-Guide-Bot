-- MySQL schema for Exam Guide Bot

CREATE DATABASE IF NOT EXISTS exam_guide_bot;
USE exam_guide_bot;

-- Users table
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(120) NOT NULL UNIQUE,
    password VARCHAR(255) NOT NULL,
    role ENUM('admin', 'student') NOT NULL,
    register_no VARCHAR(50),
    department VARCHAR(100),
    year VARCHAR(20),
    batch VARCHAR(20),
    semester INT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Subjects table
CREATE TABLE IF NOT EXISTS subjects (
    id INT AUTO_INCREMENT PRIMARY KEY,
    semester INT NOT NULL,
    subject_name VARCHAR(200) NOT NULL,
    status ENUM('active', 'inactive') DEFAULT 'active'
);

-- Materials table
CREATE TABLE IF NOT EXISTS materials (
    id INT AUTO_INCREMENT PRIMARY KEY,
    semester INT NOT NULL,
    subject VARCHAR(200) NOT NULL,
    unit INT NOT NULL,
    title VARCHAR(255) NOT NULL,
    content TEXT NOT NULL,
    pdf_url VARCHAR(500),
    video_url VARCHAR(500),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- Requests table
CREATE TABLE IF NOT EXISTS requests (
    id INT AUTO_INCREMENT PRIMARY KEY,
    student_id INT NOT NULL,
    semester INT,
    subject VARCHAR(200),
    unit INT,
    message TEXT,
    status ENUM('pending', 'resolved') DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (student_id) REFERENCES users(id) ON DELETE CASCADE
);

-- Seed default subjects for semesters 1-8 (3-4 each)
INSERT INTO subjects (semester, subject_name) VALUES
-- Semester 1
(1, 'Engineering Mathematics I'),
(1, 'Physics'),
(1, 'Programming in C'),
(1, 'Basic Electrical Engineering'),
-- Semester 2
(2, 'Engineering Mathematics II'),
(2, 'Data Structures'),
(2, 'Chemistry'),
(2, 'Discrete Mathematics'),
-- Semester 3
(3, 'Object Oriented Programming'),
(3, 'Digital Logic'),
(3, 'Database Management Systems'),
(3, 'Computer Architecture'),
-- Semester 4
(4, 'Operating Systems'),
(4, 'Design and Analysis of Algorithms'),
(4, 'Computer Networks'),
(4, 'Software Engineering'),
-- Semester 5
(5, 'Theory of Computation'),
(5, 'Microprocessors and Microcontrollers'),
(5, 'Web Technologies'),
(5, 'Compiler Design'),
-- Semester 6
(6, 'Machine Learning'),
(6, 'Artificial Intelligence'),
(6, 'Distributed Systems'),
(6, 'Mobile Computing'),
-- Semester 7
(7, 'Cloud Computing'),
(7, 'Big Data Analytics'),
(7, 'Information Security'),
(7, 'Internet of Things'),
-- Semester 8
(8, 'Deep Learning'),
(8, 'Blockchain Technologies'),
(8, 'Human Computer Interaction'),
(8, 'Project Work')
ON DUPLICATE KEY UPDATE subject_name = VALUES(subject_name);

-- Seed default unit-wise materials (simple generic content)
-- For each subject (1-8 semesters), units 1-5 with default line
INSERT INTO materials (semester, subject, unit, title, content)
SELECT s.semester,
       s.subject_name,
       u.unit,
       CONCAT('Unit ', u.unit, ' - ', s.subject_name),
       CONCAT(
           'Key points of ', s.subject_name,
           ' – Unit ', u.unit,
           ': definitions, formulas, examples, 2-mark and 16-mark questions.'
       )
FROM subjects s
CROSS JOIN (
    SELECT 1 AS unit UNION ALL
    SELECT 2 UNION ALL
    SELECT 3 UNION ALL
    SELECT 4 UNION ALL
    SELECT 5
) u;


