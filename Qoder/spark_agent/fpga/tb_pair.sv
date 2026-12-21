`timescale 1ns/1ps
// Collect the real UART output of the RTL, not the internal payload. Simulation only.
module tb_pair;
    reg clk=0, reset_n=0;
    localparam integer CPB=3;
    wire tx;
    spark_top #(.CLOCK_HZ(115200*CPB),.BAUD(115200)) dut(.clk(clk),.reset_n(reset_n),.uart_tx(tx));
    always #5 clk=~clk;
    integer fd,n,i,k;
    reg [7:0] recv;
    reg [191:0] expected;
    reg [7:0] checksum;
    reg [191:0] received;
    reg [159:0] natural [0:383];
    integer pass_index, step_index, differences=0, changed_actions=0;
    integer emitted=0;
    initial begin #15000000; $fatal(1,"UART stream stalled"); end
    always @(posedge clk) if(dut.valid) begin
        if(^dut.payload===1'bx || dut.busy!==0) $fatal(1,"invalid frame launch");
        expected<=dut.payload;
        emitted<=emitted+1;
    end
    initial begin
        fd=$fopen("rtl_only.bin","wb");
        if(!fd) $fatal(1,"output unavailable");
        repeat(5) @(negedge clk);
        reset_n=1;
        for(n=0;n<1009;n=n+1) begin
            checksum=0;
            for(i=0;i<27;i=i+1) begin
                @(negedge tx);
                @(negedge clk);
                if(tx!==0 || dut.fault!==0) $fatal(1,"start or fault");
                for(k=0;k<8;k=k+1) begin
                    repeat(CPB) @(negedge clk);
                    recv[k]=tx;
                end
                repeat(CPB) @(negedge clk);
                if(tx!==1 || ^recv===1'bx) $fatal(1,"framing");
                if(i==0 && recv!==8'ha5) $fatal(1,"header");
                if(i==1 && recv!==8'h5a) $fatal(1,"header");
                if(i>=2 && i<26) begin
                    if(recv!==expected[(i-2)*8 +: 8]) $fatal(1,"payload");
                    received[(i-2)*8 +: 8]=recv;
                    checksum=checksum^recv;
                end
                if(i==26 && recv!==checksum) $fatal(1,"checksum");
                if(n<1008) $fwrite(fd,"%c",recv);
            end
            // Verify the decoded wire protocol independently of the serializer input.
            pass_index=n<384?0:(n<696?1:(n<1008?2:3));
            step_index=n<384?n:(n<696?n-312:(n<1008?n-624:384));
            if(received[31:0]!=={step_index[15:0],pass_index[7:0],8'hb4}) $fatal(1,"bad pass or tick");
            if(n<384) begin
                natural[n]=received[191:32];
                if(n<72 && received[111:32]!==received[191:112]) $fatal(1,"unequal prefix");
                if(n>=192 && received[33:32]!=received[113:112]) differences=differences+1;
            end else if(n<696) begin
                if(natural[step_index]!==received[191:32]) $fatal(1,"non-deterministic replay");
            end else if(n<1008) begin
                if(received[111:32]!==natural[step_index][79:0]) $fatal(1,"control contamination");
                if(n==696 && (natural[72]^received[191:32])!==(160'd1<<85)) $fatal(1,"wrong intervention");
                if(n>696 && received[113:112]!=natural[step_index][81:80]) changed_actions=changed_actions+1;
            end
        end
        $fclose(fd);
        if(emitted!=1009 || dut.fault!==0) $fatal(1,"count or fault");
        $display("observed natural and intervention action differences: %0d %0d",differences,changed_actions);
        if(!differences || !changed_actions) $fatal(1,"missing action divergence");
        $display("RTL ONLY: 1008 UART frames and live continuation, no board evidence");
        $finish;
    end
endmodule
