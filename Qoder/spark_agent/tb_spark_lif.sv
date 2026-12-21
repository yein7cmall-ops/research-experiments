`timescale 1ns/1ps
// Run verify.py: it generates vectors.txt in an isolated working directory and
// invokes iverilog -g2012 + vvp when available. Each line is one rising edge.
// For another simulator: verify.py --vectors; run this top in the same directory.
module tb_spark_lif;
    reg clk, rst, clear_state, cfg_we, step_en, learn_en;
    reg [2:0] cfg_src, cfg_dst;
    reg signed [7:0] cfg_w_q;
    reg [5:0] stim;
    wire [5:0] spikes;
    wire [2:0] population;
    wire [8:0] wave_q;
    wire [23:0] mem_q;
    wire signed [7:0] w_bc_q;
    spark_lif dut (.*);

    reg [5:0] s;
    reg [2:0] n;
    reg [8:0] p;
    reg [23:0] v;
    reg [7:0] w;
    integer fd, fields, edges;
    initial begin
        clk = 0;
        edges = 0;
        fd = $fopen("vectors.txt", "r");
        if (!fd) $fatal(1, "Missing vectors.txt: run verify.py --vectors");
        while (!$feof(fd)) begin
            fields = $fscanf(fd, "%h %h %h %h %h %h %h %h %h %h %h %h %h %h\n",
                rst, clear_state, cfg_we, cfg_src, cfg_dst, cfg_w_q,
                step_en, stim, learn_en, s, n, p, v, w);
            if (fields == 14) begin
                #5 clk = 1;
                #1; // after nonblocking assignments
                edges = edges + 1;
                if ({spikes,population,wave_q,mem_q,w_bc_q} !== {s,n,p,v,w})
                    $fatal(1, "line %0d: got S,N,P,V,W=%h,%h,%h,%h,%h want %h,%h,%h,%h,%h",
                        edges, spikes, population, wave_q, mem_q, w_bc_q, s, n, p, v, w);
                #4 clk = 0;
            end else if (fields != -1 || !$feof(fd)) $fatal(1, "Malformed vectors at %0d", edges+1);
        end
        $fclose(fd);
        if (edges == 0) $fatal(1, "No vectors");
        $display("RTL PASS: %0d edges", edges);
        $finish;
    end
endmodule
